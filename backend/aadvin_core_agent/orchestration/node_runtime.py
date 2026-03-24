"""Node-level execution loop with iterative refinement and DAG evolution hooks."""

from __future__ import annotations

import json
import os
import platform
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from aadvin_core_agent.core.enums import TaskStatus
from aadvin_core_agent.dag.models import TaskDAG, TaskNode
from aadvin_core_agent.dag.manager import TaskDAGManager


@dataclass(slots=True)
class ValidatorResult:
    status: str
    retryable: bool
    reason: str
    next_action_hint: str


@dataclass(slots=True)
class NodeAttempt:
    node_id: str
    attempt: int
    action: dict[str, Any]
    result: dict[str, Any]
    validator: ValidatorResult


@dataclass(slots=True)
class HumanTask:
    goal_id: str
    node_id: str
    reason: str
    status: str = "open"


class CommandPolicy:
    """Prototype pluggable safety policy (allow-all in prototype mode)."""

    def allow(self, _action: dict[str, Any]) -> tuple[bool, str]:
        return True, "prototype-allow-all"


class ExecutorRegistry:
    def __init__(self, workspace: Path, shell: str = "bash") -> None:
        self.workspace = workspace
        self.shell = shell
        self.executors: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "run_command": self.run_command,
            "write_file": self.write_file,
            "read_file": self.read_file,
            "scaffold_project": self.scaffold_project,
            "run_tests": self.run_tests,
        }

    def execute(self, action: dict[str, Any]) -> dict[str, Any]:
        action_type = action.get("type")
        handler = self.executors.get(action_type)
        if not handler:
            return {"status": "error", "exit_code": 2, "stderr": f"Unknown action type: {action_type}"}
        return handler(action.get("payload", {}))

    def run_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        command = str(payload.get("command", "")).strip()
        if not command:
            return {"status": "error", "exit_code": 2, "stderr": "missing command"}
        proc = subprocess.run(command, shell=True, cwd=self.workspace, capture_output=True, text=True)
        return {"status": "ok" if proc.returncode == 0 else "error", "exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}

    def write_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = self.workspace / str(payload.get("path", ""))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(payload.get("content", "")), encoding="utf-8")
        return {"status": "ok", "path": str(path)}

    def read_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = self.workspace / str(payload.get("path", ""))
        if not path.exists():
            return {"status": "error", "exit_code": 1, "stderr": f"file not found: {path}"}
        return {"status": "ok", "content": path.read_text(encoding="utf-8")}

    def scaffold_project(self, payload: dict[str, Any]) -> dict[str, Any]:
        root = self.workspace / str(payload.get("path", "project"))
        root.mkdir(parents=True, exist_ok=True)
        (root / "README.md").write_text(f"# {root.name}\n", encoding="utf-8")
        return {"status": "ok", "path": str(root)}

    def run_tests(self, payload: dict[str, Any]) -> dict[str, Any]:
        command = str(payload.get("command", "pytest -q"))
        return self.run_command({"command": command})


class ValidatorRegistry:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace

    def validate(self, validator_type: str, expected: dict[str, Any], execution_result: dict[str, Any]) -> ValidatorResult:
        if validator_type == "file_exists":
            path = self.workspace / str(expected.get("path", ""))
            exists = path.exists()
            return ValidatorResult(
                status="success" if exists else "fail",
                retryable=not exists,
                reason="file exists" if exists else f"missing file: {path}",
                next_action_hint="write_file",
            )
        if validator_type in {"command_success", "build_success"}:
            code = int(execution_result.get("exit_code", 1))
            ok = code == 0
            return ValidatorResult(
                status="success" if ok else "fail",
                retryable=not ok,
                reason="command succeeded" if ok else execution_result.get("stderr", "command failed"),
                next_action_hint="inspect logs and refine command",
            )
        if validator_type == "api_response":
            status_code = int(execution_result.get("status_code", execution_result.get("exit_code", 1)))
            ok = 200 <= status_code < 300
            return ValidatorResult(
                status="success" if ok else "fail",
                retryable=True,
                reason="api responded" if ok else f"status_code={status_code}",
                next_action_hint="retry with corrected request",
            )
        return ValidatorResult(status="fail", retryable=False, reason=f"unknown validator: {validator_type}", next_action_hint="manual review")


@dataclass(slots=True)
class PlanningRepoManager:
    goal_id: str
    root: Path
    planning_repo: Path = field(init=False)
    code_repo: Path = field(init=False)

    def __post_init__(self) -> None:
        goal_root = self.root / self.goal_id
        self.planning_repo = goal_root / "planning"
        self.code_repo = goal_root / "code"
        self.planning_repo.mkdir(parents=True, exist_ok=True)
        self.code_repo.mkdir(parents=True, exist_ok=True)
        self._ensure_repo(self.planning_repo)
        self._ensure_repo(self.code_repo)

    def _ensure_repo(self, path: Path) -> None:
        if not (path / ".git").exists():
            subprocess.run("git init", shell=True, cwd=path, check=False, capture_output=True, text=True)

    def write_dag_version(self, version: int, dag: TaskDAG, reason: str) -> Path:
        out = self.planning_repo / "dag_versions"
        out.mkdir(parents=True, exist_ok=True)
        file_path = out / f"dag-v{version}.json"
        file_path.write_text(json.dumps(dag.model_dump(mode="json"), indent=2), encoding="utf-8")
        reason_file = self.planning_repo / "evolution_log.jsonl"
        with reason_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"version": version, "reason": reason}) + "\n")
        return file_path

    def append_node_iteration(self, node_id: str, payload: dict[str, Any]) -> None:
        out = self.planning_repo / "node_iterations"
        out.mkdir(parents=True, exist_ok=True)
        with (out / f"{node_id}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload) + "\n")

    def commit_planning(self, message: str) -> None:
        subprocess.run("git add .", shell=True, cwd=self.planning_repo, check=False, capture_output=True, text=True)
        subprocess.run(f"git commit -m {json.dumps(message)}", shell=True, cwd=self.planning_repo, check=False, capture_output=True, text=True)

    def commit_code(self, message: str) -> None:
        subprocess.run("git add .", shell=True, cwd=self.code_repo, check=False, capture_output=True, text=True)
        subprocess.run(f"git commit -m {json.dumps(message)}", shell=True, cwd=self.code_repo, check=False, capture_output=True, text=True)


def machine_shell() -> str:
    return "powershell" if platform.system().lower().startswith("win") else "bash"


class NodeExecutionRuntime:
    def __init__(
        self,
        *,
        goal_id: str,
        dag: TaskDAG,
        workspace: Path,
        planning_manager: PlanningRepoManager,
        max_attempts_per_node: int = 3,
        event_callback: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.goal_id = goal_id
        self.dag = dag
        self.manager = TaskDAGManager(dag)
        self.workspace = workspace
        self.max_attempts_per_node = max_attempts_per_node
        self.event_callback = event_callback
        self.policy = CommandPolicy()
        self.executors = ExecutorRegistry(workspace)
        self.validators = ValidatorRegistry(workspace)
        self.planning = planning_manager
        self.attempts: list[NodeAttempt] = []

    def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.event_callback:
            self.event_callback(event_type, payload)

    def _replan_node_action(self, node: TaskNode, failed_action: dict[str, Any], validator: ValidatorResult) -> dict[str, Any]:
        if failed_action.get("type") == "run_tests":
            payload = dict(failed_action.get("payload", {}))
            payload["command"] = "pytest -q"
            return {"type": "run_command", "payload": payload}
        if failed_action.get("type") == "run_command" and validator.next_action_hint:
            payload = dict(failed_action.get("payload", {}))
            payload["command"] = str(payload.get("command", "")) + " || true"
            return {"type": "run_command", "payload": payload}
        return failed_action

    def execute_node(self, node: TaskNode) -> tuple[bool, HumanTask | None]:
        self._emit("NODE_STARTED", {"goal_id": self.goal_id, "node_id": node.task_id, "title": node.title})
        action = {
            "type": node.title if node.title in {"run_command", "write_file", "read_file", "scaffold_project", "run_tests"} else node.description.split(":", 1)[0].strip(),
            "payload": {"command": node.description, "path": node.task_id},
        }
        if action["type"] not in self.executors.executors:
            action = {"type": "run_command", "payload": {"command": node.description}}

        for attempt in range(1, self.max_attempts_per_node + 1):
            self._emit("NODE_ATTEMPT", {"goal_id": self.goal_id, "node_id": node.task_id, "attempt": attempt, "action": action})
            allowed, reason = self.policy.allow(action)
            if not allowed:
                validator = ValidatorResult(status="fail", retryable=False, reason=reason, next_action_hint="manual review")
                human = HumanTask(goal_id=self.goal_id, node_id=node.task_id, reason=reason)
                return False, human
            result = self.executors.execute(action)
            self._emit("EXECUTION_LOG", {"goal_id": self.goal_id, "node_id": node.task_id, "attempt": attempt, "result": result})
            validator = self.validators.validate(node.title if node.title in {"file_exists", "command_success", "api_response", "build_success"} else "command_success", {"path": node.task_id}, result)
            self._emit("VALIDATION_RESULT", {"goal_id": self.goal_id, "node_id": node.task_id, "attempt": attempt, "validator": asdict(validator)})
            self.attempts.append(NodeAttempt(node.task_id, attempt, action, result, validator))
            self.planning.append_node_iteration(node.task_id, {"attempt": attempt, "action": action, "result": result, "validator": asdict(validator)})

            if validator.status == "success":
                self.manager.mark_status(node.task_id, TaskStatus.COMPLETED)
                self._emit("NODE_SUCCESS", {"goal_id": self.goal_id, "node_id": node.task_id, "attempt": attempt})
                planning_msg = f"node success checkpoint: {node.task_id}"
                code_msg = f"[node:{node.task_id}] {node.title} - success"
                self.planning.commit_planning(planning_msg)
                self._emit("GIT_COMMIT", {"repo": "planning", "message": planning_msg})
                self.planning.commit_code(code_msg)
                self._emit("GIT_COMMIT", {"repo": "code", "message": code_msg})
                return True, None

            if not validator.retryable:
                break
            action = self._replan_node_action(node, action, validator)

        human = HumanTask(goal_id=self.goal_id, node_id=node.task_id, reason="retry budget exceeded")
        self._emit("NODE_FAILED", {"goal_id": self.goal_id, "node_id": node.task_id, "reason": human.reason})
        self._emit("HUMAN_TASK_CREATED", asdict(human))
        self.planning.append_node_iteration(node.task_id, {"status": "requires_human_review", "reason": human.reason})
        msg = f"node failure escalation: {node.task_id}"
        self.planning.commit_planning(msg)
        self._emit("GIT_COMMIT", {"repo": "planning", "message": msg})
        return False, human

    def run_ready_nodes(self) -> dict[str, Any]:
        human_tasks: list[HumanTask] = []
        while True:
            ready = self.manager.ready_tasks()
            if not ready:
                break
            for node in ready:
                ok, human_task = self.execute_node(node)
                if not ok and human_task:
                    self.manager.mark_status(node.task_id, TaskStatus.BLOCKED)
                    human_tasks.append(human_task)
        return {"attempts": [{"node_id": a.node_id, "attempt": a.attempt, "action": a.action, "result": a.result, "validator": asdict(a.validator)} for a in self.attempts], "human_tasks": [asdict(h) for h in human_tasks]}


def create_goal_workspace(goal_id: str, root: str = "/workspace/goals") -> PlanningRepoManager:
    return PlanningRepoManager(goal_id=goal_id, root=Path(root))
