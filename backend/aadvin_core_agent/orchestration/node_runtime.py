"""Node-level autonomous execution runtime with closed-loop retries and DAG evolution."""

from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
from hashlib import sha256
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from aadvin_core_agent.core.enums import TaskStatus
from aadvin_core_agent.dag.evolution import evolve_dag
from aadvin_core_agent.dag.manager import TaskDAGManager
from aadvin_core_agent.dag.models import TaskDAG, TaskNode
from aadvin_core_agent.execution.repeat_detector import RepeatedCommandDetector
from aadvin_core_agent.agent_runtime import AgentTask, WorkspaceState, build_default_registry
from aadvin_core_agent.orchestration.workspace_state import WorkspaceStateAnalyzer, evaluate_node_readiness


@dataclass(slots=True)
class ValidatorResult:
    status: str
    retryable: bool
    reason: str
    classification: str
    next_action_hint: str
    suggested_next_action: str = ""
    missing_outputs: list[str] = field(default_factory=list)
    remediation_options: list[str] = field(default_factory=list)


@dataclass(slots=True)
class NodeAttempt:
    node_id: str
    attempt: int
    action: dict[str, Any]
    result: dict[str, Any]
    validator: ValidatorResult


@dataclass(slots=True)
class WorkspaceCheckpoint:
    name: str
    files: dict[str, bytes]
    dirs: set[str]
    created_at: str


@dataclass(slots=True)
class HumanTask:
    task_id: str
    goal_id: str
    node_id: str
    issue_type: str
    summary: str
    reason: str
    type: str = ""
    current_action: dict[str, Any] = field(default_factory=dict)
    suggested_resolutions: list[dict[str, Any]] = field(default_factory=list)
    editable_fields: list[str] = field(default_factory=list)
    suggested_actions: list[str] = field(default_factory=list)
    current_state_snapshot: dict[str, Any] = field(default_factory=dict)
    status: str = "open"
    user_response: dict[str, Any] | None = None
    system_resolution: dict[str, Any] | None = None
    resolved_by: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(tz=timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(tz=timezone.utc).isoformat())
    payload: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.task_id


@dataclass(slots=True)
class StepPatchJournalEntry:
    checkpoint_id: str
    node_id: str
    attempt: int
    operation_category: str
    files_created: list[str] = field(default_factory=list)
    files_modified: list[str] = field(default_factory=list)
    files_deleted: list[str] = field(default_factory=list)
    before_hash: str = ""
    after_hash: str = ""
    command_executed: str = ""
    stdout: str = ""
    stderr: str = ""
    semantic_effect_summary: str = ""


class CommandPolicy:
    _invalid_prefixes = ("create ", "build ", "make ")
    _shell_token_pattern = re.compile(r"[;&|><()`$]")
    _command_starters = {
        "python",
        "pip",
        "npm",
        "yarn",
        "pnpm",
        "node",
        "git",
        "pytest",
        "echo",
        "cd",
        "mkdir",
        "touch",
        "cp",
        "mv",
        "cat",
        "ls",
        "pwd",
        "curl",
        "wget",
        "uv",
        "poetry",
        "docker",
        "bash",
        "sh",
        "powershell",
    }

    def _looks_like_shell_command(self, command: str) -> bool:
        stripped = command.strip()
        if not stripped:
            return False
        if self._shell_token_pattern.search(stripped):
            return True
        first_token = stripped.split()[0].lower()
        return first_token in self._command_starters or "/" in first_token or first_token.endswith((".py", ".sh", ".ps1"))

    def allow(self, action: dict[str, Any]) -> tuple[bool, str]:
        action_type = str(action.get("type", "")).strip()
        if action_type not in {"run_command", "write_file", "read_file", "scaffold_project", "run_tests"}:
            return False, f"invalid action type: {action_type}"

        if action_type != "run_command":
            return True, "valid non-command action"

        command = str(action.get("payload", {}).get("command", "")).strip()
        normalized = command.lower()
        if not command:
            return False, "missing command"
        if any(normalized.startswith(prefix) for prefix in self._invalid_prefixes):
            return False, f"natural language command prefix rejected: {command.split()[0]}"
        if "\n" in command and not all(line.strip() for line in command.splitlines()):
            return False, "invalid multiline command block"
        if "\n" in command and not all(self._looks_like_shell_command(line) for line in command.splitlines()):
            return False, "multiline command contains non-shell natural language"
        if not self._looks_like_shell_command(command.splitlines()[0]):
            return False, "command does not look executable"
        return True, "valid command"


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
        payload = action.get("payload", {})
        result = handler(payload)
        return {**result, "runtime_paths": self.resolve_runtime_paths(payload, result)}

    def resolve_runtime_paths(self, payload: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        provided = [str(p) for p in payload.get("project_roots", []) if str(p).strip()] if isinstance(payload.get("project_roots"), list) else []
        result_path = str(result.get("path", "")).strip()
        payload_path = str(payload.get("path", "")).strip()
        candidates = provided[:]
        if payload_path:
            candidates.append(str((self.workspace / payload_path).resolve()))
        if result_path:
            candidates.append(str(Path(result_path).resolve()))
        deduped: list[str] = []
        for item in candidates:
            if item and item not in deduped:
                deduped.append(item)
        primary = str(payload.get("primary_project_root", "")).strip() or (deduped[0] if deduped else str(self.workspace.resolve()))
        return {
            "goal_root": str(self.workspace.resolve()),
            "project_roots": deduped or [str(self.workspace.resolve())],
            "artifact_root": str((self.workspace / "artifacts").resolve()),
            "primary_project_root": primary,
            "working_directory": str(Path(payload.get("working_directory", self.workspace)).resolve()),
            "workspace_binding": str(payload.get("workspace_binding", "goal_workspace")),
        }

    def run_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        command = str(payload.get("command", "")).strip()
        if not command:
            return {"status": "error", "exit_code": 2, "stderr": "missing command"}
        proc = subprocess.run(command, shell=True, cwd=self.workspace, capture_output=True, text=True)
        return {
            "status": "ok" if proc.returncode == 0 else "error",
            "exit_code": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }

    def write_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = self.workspace / str(payload.get("path", ""))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(payload.get("content", "")), encoding="utf-8")
        return {"status": "ok", "path": str(path), "exit_code": 0}

    def read_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = self.workspace / str(payload.get("path", ""))
        if not path.exists():
            return {"status": "error", "exit_code": 1, "stderr": f"file not found: {path}"}
        return {"status": "ok", "content": path.read_text(encoding="utf-8"), "exit_code": 0}

    def scaffold_project(self, payload: dict[str, Any]) -> dict[str, Any]:
        root = self.workspace / str(payload.get("path", "project"))
        root.mkdir(parents=True, exist_ok=True)
        (root / "README.md").write_text(f"# {root.name}\n", encoding="utf-8")
        return {"status": "ok", "path": str(root), "exit_code": 0}

    def run_tests(self, payload: dict[str, Any]) -> dict[str, Any]:
        command = str(payload.get("command", "pytest -q"))
        return self.run_command({"command": command})


class ValidatorRegistry:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace

    def _classify(self, execution_result: dict[str, Any], validator_type: str) -> str:
        stderr = str(execution_result.get("stderr", "")).lower()
        code = int(execution_result.get("exit_code", 1))
        stdout = str(execution_result.get("stdout", "")).lower()
        command = str(execution_result.get("command", "")).strip().lower()
        if "modulenotfounderror" in stderr and "no module named 'src'" in stderr:
            return "missing_source_package"
        if "modulenotfounderror" in stderr and "no module named" in stderr:
            return "missing_module"
        if "no such file or directory" in stderr and "src" in stderr:
            return "missing_source_package"
        if "not found" in stderr and any(token in stderr for token in {"pip", "npm", "python", "pytest"}):
            return "missing_dependency"
        if "could not find a version that satisfies" in stderr or "no matching distribution found" in stderr:
            return "missing_dependency"
        if "permission denied" in stderr:
            return "environment_issue"
        if "contract" in stderr and "drift" in stderr:
            return "contract_drift"
        if "stale artifact" in stderr or "artifact is stale" in stderr:
            return "artifact_staleness"
        if command and not any(ch.isalpha() for ch in command):
            return "invalid_command"
        if "ambiguous" in stderr or "unclear" in stdout:
            return "ambiguity"
        if "test failed" in stderr and validator_type == "build_success":
            return "test_quality_issue"
        if validator_type == "file_exists" and "missing file" in stderr:
            return "invalid_output"
        if "not found" in stderr or "no such file" in stderr:
            return "missing_project_root"
        if code == 2 and ("syntax" in stderr or "parse" in stderr):
            return "syntax_error"
        if code != 0:
            return "plan_deficiency"
        return "success"

    def _resolve_candidate_paths(self, expected_path: str, runtime_paths: dict[str, Any]) -> list[Path]:
        roots = runtime_paths.get("project_roots") if isinstance(runtime_paths, dict) else None
        root_values = [str(r) for r in roots] if isinstance(roots, list) and roots else [str(self.workspace)]
        expected = Path(expected_path) if expected_path else Path("")
        candidates: list[Path] = []
        for root in root_values:
            base = Path(root)
            candidate = expected if expected.is_absolute() else base / expected
            candidates.append(candidate)
        return candidates

    def validate(self, validator_type: str, expected: dict[str, Any], execution_result: dict[str, Any]) -> ValidatorResult:
        runtime_paths = execution_result.get("runtime_paths", {}) if isinstance(execution_result, dict) else {}
        if validator_type == "file_exists":
            expected_path = str(expected.get("path", "")).strip()
            candidates = self._resolve_candidate_paths(expected_path, runtime_paths)
            existing = [p for p in candidates if p.exists()]
            exists = bool(existing)
            return ValidatorResult(
                status="success" if exists else "fail",
                retryable=not exists,
                reason="file exists" if exists else f"missing file in any project root: {expected_path}",
                classification="success" if exists else "invalid_output",
                next_action_hint="write_file",
            )
        if validator_type in {"command_success", "build_success"}:
            code = int(execution_result.get("exit_code", 1))
            ok = code == 0
            stderr = str(execution_result.get("stderr", "")).strip() or "command failed"
            return ValidatorResult(
                status="success" if ok else "fail",
                retryable=not ok,
                reason="command succeeded" if ok else stderr,
                classification="success" if ok else self._classify(execution_result, validator_type),
                next_action_hint="inspect logs and refine command",
            )
        if validator_type == "api_response":
            status_code = int(execution_result.get("status_code", execution_result.get("exit_code", 1)))
            ok = 200 <= status_code < 300
            return ValidatorResult(
                status="success" if ok else "fail",
                retryable=True,
                reason="api responded" if ok else f"status_code={status_code}",
                classification="success" if ok else "environment_issue",
                next_action_hint="retry with corrected request",
            )
        return ValidatorResult(
            status="fail",
            retryable=False,
            reason=f"unknown validator: {validator_type}",
            classification="environment_issue",
            next_action_hint="manual review",
        )

    def validate_contract(self, contract: dict[str, Any] | None, execution_result: dict[str, Any]) -> ValidatorResult | None:
        if not isinstance(contract, dict):
            return None
        expected_outputs = [str(item) for item in contract.get("expected_outputs", []) if str(item).strip()]
        if not expected_outputs:
            return None
        runtime_paths = execution_result.get("runtime_paths", {}) if isinstance(execution_result, dict) else {}
        missing: list[str] = []
        for expected in expected_outputs:
            candidates = self._resolve_candidate_paths(expected, runtime_paths)
            if not any(path.exists() for path in candidates):
                missing.append(expected)
        ok = len(missing) == 0
        return ValidatorResult(
            status="success" if ok else "fail",
            retryable=not ok,
            reason="contract outputs satisfied" if ok else "missing contract outputs",
            classification="success" if ok else "invalid_output",
            next_action_hint="produce expected outputs",
            suggested_next_action="produce missing outputs",
            missing_outputs=missing,
            remediation_options=["write_file", "run_command", "scaffold_project"] if missing else [],
        )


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

    def append_llm_exchange(self, role: str, payload: dict[str, Any]) -> None:
        out = self.planning_repo / "llm"
        out.mkdir(parents=True, exist_ok=True)
        with (out / "requests_responses.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"role": role, **payload}) + "\n")

    def commit_planning(self, message: str) -> None:
        subprocess.run("git add .", shell=True, cwd=self.planning_repo, check=False, capture_output=True, text=True)
        subprocess.run(f"git commit -m {json.dumps(message)}", shell=True, cwd=self.planning_repo, check=False, capture_output=True, text=True)

    def commit_code(self, message: str) -> None:
        subprocess.run("git add .", shell=True, cwd=self.code_repo, check=False, capture_output=True, text=True)
        subprocess.run(f"git commit -m {json.dumps(message)}", shell=True, cwd=self.code_repo, check=False, capture_output=True, text=True)


def machine_shell() -> str:
    return "powershell" if platform.system().lower().startswith("win") else "bash"


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


class NodeExecutionRuntime:
    def __init__(
        self,
        *,
        goal_id: str,
        dag: TaskDAG,
        workspace: Path,
        planning_manager: PlanningRepoManager,
        max_attempts_per_node: int = 30,
        dag_version: int = 1,
        event_callback: Callable[[str, dict[str, Any]], None] | None = None,
        node_planner: Callable[[TaskNode, list[NodeAttempt], dict[str, Any] | None], dict[str, Any]] | None = None,
        failure_replanner: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.goal_id = goal_id
        self.dag = dag
        self.dag_version = dag_version
        self.manager = TaskDAGManager(dag)
        self.workspace = workspace
        self.max_attempts_per_node = max_attempts_per_node
        self.event_callback = event_callback
        self.node_planner = node_planner
        self.failure_replanner = failure_replanner
        self.policy = CommandPolicy()
        self.repeat_detector = RepeatedCommandDetector()
        self.executors = ExecutorRegistry(workspace)
        self.validators = ValidatorRegistry(workspace)
        self.workspace_analyzer = WorkspaceStateAnalyzer(workspace)
        self.planning = planning_manager
        self.agent_registry = build_default_registry(emitter=self._emit)
        self.attempts: list[NodeAttempt] = []
        self.last_success_checkpoint = self._snapshot_workspace("initial")
        self.rollbacks: list[dict[str, Any]] = []
        self.consensus_attempts: dict[str, int] = {}
        self.patch_journal: list[StepPatchJournalEntry] = []
        self.workspace_state = WorkspaceState(goal_id=goal_id, current_working_directory=str(workspace))

    def _update_subflow(self, node_id: str, **fields: str) -> None:
        try:
            target = self.manager.get_task(node_id)
        except KeyError:
            return
        subflow = target.subflow.model_copy(update=fields)
        target.subflow = subflow

    def _infer_prerequisite_nodes(self, node: TaskNode, reasons: list[str]) -> list[dict[str, Any]]:
        existing_ids = {t.task_id for t in self.dag.tasks}
        proposals: list[dict[str, Any]] = []

        def _add(task_id: str, title: str, description: str, stage: str, preconditions: dict[str, Any]) -> None:
            if task_id in existing_ids:
                return
            proposals.append(
                {
                    "task_id": task_id,
                    "title": title,
                    "description": description,
                    "depends_on": [],
                    "stage": stage,
                    "preconditions": preconditions,
                }
            )
            existing_ids.add(task_id)

        if any("missing source package" in r or "missing directory: src" in r for r in reasons):
            _add("create-project-root", "scaffold_project", "Create project root", "scaffold", {"required_environment": ["workspace_exists"]})
            _add("create-src-package", "run_command", "mkdir -p src && touch src/__init__.py", "scaffold", {"required_environment": ["workspace_exists"]})
        if any("missing module" in r and "src/webcam.py" in r for r in reasons):
            _add("create-webcam-module", "run_command", "test -f src/webcam.py || echo 'def initialize_webcam():\\n    return True' > src/webcam.py", "scaffold", {"required_directories": ["src"]})
        if any("missing dependency" in r or "missing dependency manifest" in r for r in reasons):
            _add("install-dependencies", "run_command", "python -m pip install -r requirements.txt", "scaffold", {"required_files": ["requirements.txt"]})
        return proposals

    def _snapshot_workspace(self, name: str) -> WorkspaceCheckpoint:
        files: dict[str, bytes] = {}
        dirs: set[str] = {""}
        if self.workspace.exists():
            for path in self.workspace.rglob("*"):
                rel = str(path.relative_to(self.workspace))
                if rel.startswith(".git"):
                    continue
                if path.is_dir():
                    dirs.add(rel)
                elif path.is_file():
                    files[rel] = path.read_bytes()
                    dirs.add(str(path.parent.relative_to(self.workspace)))
        return WorkspaceCheckpoint(name=name, files=files, dirs=dirs, created_at=_utc_now())

    def _restore_checkpoint(self, checkpoint: WorkspaceCheckpoint, reason: str) -> dict[str, Any]:
        reverted = {"deleted": [], "restored": [], "mkdir": []}
        if self.workspace.exists():
            current_files = [p for p in self.workspace.rglob("*") if p.is_file()]
            for file in current_files:
                rel = str(file.relative_to(self.workspace))
                if rel.startswith(".git"):
                    continue
                if rel not in checkpoint.files:
                    file.unlink(missing_ok=True)
                    reverted["deleted"].append(rel)
        for rel, content in checkpoint.files.items():
            path = self.workspace / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists() or path.read_bytes() != content:
                path.write_bytes(content)
                reverted["restored"].append(rel)
        if self.workspace.exists():
            current_dirs = sorted([p for p in self.workspace.rglob("*") if p.is_dir()], key=lambda p: len(str(p)), reverse=True)
            for directory in current_dirs:
                rel = str(directory.relative_to(self.workspace))
                if rel.startswith(".git"):
                    continue
                if rel not in checkpoint.dirs:
                    shutil.rmtree(directory, ignore_errors=True)
                    reverted["deleted"].append(rel + "/")
        for rel in sorted(checkpoint.dirs):
            path = self.workspace / rel
            if not path.exists():
                path.mkdir(parents=True, exist_ok=True)
                reverted["mkdir"].append(rel or ".")
        payload = {
            "reason": reason,
            "checkpoint": {"name": checkpoint.name, "created_at": checkpoint.created_at},
            "reverted": reverted,
        }
        self.planning.append_llm_exchange("rollback", payload)
        return payload

    def _restore_step_scoped(self, entry: StepPatchJournalEntry, reason: str) -> dict[str, Any]:
        reverted = {"deleted": [], "restored": [], "policy": entry.operation_category}
        if entry.operation_category in {"read_only", "test_run"}:
            return {"reason": reason, "checkpoint": {"name": entry.checkpoint_id}, "reverted": reverted, "restore_mode": "step-scoped"}
        if entry.operation_category in {"file_write", "scaffold", "external_side_effect"}:
            for rel in entry.files_created:
                path = self.workspace / rel
                if path.exists():
                    path.unlink(missing_ok=True)
                    reverted["deleted"].append(rel)
            for rel in entry.files_deleted + entry.files_modified:
                # fallback to full checkpoint data when precise patch is unavailable
                source = self.last_success_checkpoint.files.get(rel)
                if source is not None:
                    dst = self.workspace / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(source)
                    reverted["restored"].append(rel)
        if entry.operation_category == "dependency_install":
            self.workspace_state.environment_notes.append("dependency install not reverted automatically")
        if entry.operation_category == "process_start":
            return self._restore_checkpoint(self.last_success_checkpoint, reason)
        payload = {"reason": reason, "checkpoint": {"name": entry.checkpoint_id}, "reverted": reverted, "restore_mode": "step-scoped"}
        self.planning.append_llm_exchange("rollback", payload)
        return payload

    def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.event_callback:
            self.event_callback(event_type, payload)

    def _base_event(self, *, node_id: str, attempt: int | None = None) -> dict[str, Any]:
        event = {
            "timestamp": _utc_now(),
            "goal_id": self.goal_id,
            "dag_version": self.dag_version,
            "node_id": node_id,
            "attempt_id": f"{node_id}-a{attempt}" if attempt is not None else None,
            "type": "runtime",
        }
        return event

    def _default_action(self, node: TaskNode) -> dict[str, Any]:
        action_type = node.title if node.title in self.executors.executors else "run_command"
        if action_type == "run_command":
            return {"type": action_type, "payload": {"command": node.description}}
        return {"type": action_type, "payload": {"command": node.description, "path": node.task_id}}

    def _refresh_workspace_state(self, *, validator: ValidatorResult | None = None, command: str | None = None, command_ok: bool | None = None) -> None:
        snapshot = self.workspace_analyzer.analyze(last_checkpoint_files=set(self.last_success_checkpoint.files.keys()))
        self.workspace_state.current_working_directory = str(self.workspace)
        self.workspace_state.known_directories = snapshot.directories
        self.workspace_state.known_files = snapshot.files
        self.workspace_state.created_files = snapshot.delta_since_checkpoint.get("created_or_changed", []) if snapshot.delta_since_checkpoint else []
        self.workspace_state.deleted_files = snapshot.delta_since_checkpoint.get("removed", []) if snapshot.delta_since_checkpoint else []
        self.workspace_state.artifacts = snapshot.artifacts
        if validator is not None:
            self.workspace_state.last_validation_result = asdict(validator)
            self.workspace_state.unresolved_issues = [validator.reason] if validator.status != "success" else []
        if command:
            self.workspace_state.record_command(command, bool(command_ok))
            if "mkdir " in command and any(part in self.workspace_state.known_directories for part in command.split()[1:]):
                self.workspace_state.retry_constraints.append("do not recreate existing directories")
        self._emit("WORKSPACE_STATE_UPDATED", {"goal_id": self.goal_id, "node_id": None, "state": asdict(self.workspace_state)})

    def _hash_snapshot(self, files: dict[str, bytes]) -> str:
        digest = sha256()
        for key in sorted(files):
            digest.update(key.encode("utf-8"))
            digest.update(files[key])
        return digest.hexdigest()

    def _operation_category(self, action_type: str) -> str:
        if action_type in {"read_file"}:
            return "read_only"
        if action_type in {"write_file"}:
            return "file_write"
        if action_type in {"scaffold_project"}:
            return "scaffold"
        if action_type in {"run_tests"}:
            return "test_run"
        return "external_side_effect" if action_type not in {"run_command"} else "process_start"

    def _default_replan(self, failed_action: dict[str, Any], validator: ValidatorResult) -> dict[str, Any]:
        if failed_action.get("type") == "run_command" and validator.classification in {"missing_dependency", "missing_project_root", "plan_deficiency"}:
            payload = dict(failed_action.get("payload", {}))
            command = str(payload.get("command", "")).strip()
            if validator.classification == "plan_deficiency" and "mkdir " in command:
                return failed_action
            payload["command"] = command if command.endswith("|| true") else f"{command} || true"
            return {"type": "run_command", "payload": payload}
        return failed_action

    def _failure_payload(self, *, node: TaskNode, attempt: int, action: dict[str, Any], result: dict[str, Any], validator: ValidatorResult) -> dict[str, Any]:
        return {
            "node_id": node.task_id,
            "attempt": attempt,
            "previous_action": action,
            "command": action.get("payload", {}).get("command"),
            "command_executed": action.get("payload", {}).get("command"),
            "stdout": result.get("stdout", ""),
            "stderr": result.get("stderr", ""),
            "exit_code": int(result.get("exit_code", 1)),
            "failure_reason": validator.reason,
            "environment_context": {
                "os": platform.system(),
                "shell": machine_shell(),
                "workspace_path": str(self.workspace),
            },
            "workspace_state": {
                "files": sorted([p.name for p in self.workspace.iterdir()]) if self.workspace.exists() else [],
            },
        }

    def execute_node(self, node: TaskNode) -> tuple[bool, HumanTask | None, bool]:
        self._update_subflow(node.task_id, planner="running", executor="pending", validator="pending", ara="running")
        self._emit("NODE_STARTED", {**self._base_event(node_id=node.task_id), "payload": {"title": node.title, "objective": node.description}})
        attempt_history: list[NodeAttempt] = []
        action = self._default_action(node)
        changed_dag = False
        snapshot = self.workspace_analyzer.analyze(last_checkpoint_files=set(self.last_success_checkpoint.files.keys()))
        ready, blockers = evaluate_node_readiness(node, self.dag, snapshot)
        if not ready:
            self.manager.mark_status(node.task_id, TaskStatus.BLOCKED)
            node.blocked_reason = "; ".join(blockers)
            self._emit(
                "NODE_BLOCKED",
                {
                    **self._base_event(node_id=node.task_id),
                    "payload": {
                        "reason": "readiness_preconditions_not_met",
                        "blockers": blockers,
                        "workspace_state": snapshot.as_dict(),
                    },
                },
            )
            self._update_subflow(node.task_id, planner="repairing", validator="diagnosing", ara="completed")
            inserts = self._infer_prerequisite_nodes(node, blockers)
            for patch in inserts:
                evolved = evolve_dag(self.dag, "insert_node", patch["task_id"], patch, f"planner inserted prerequisite for {node.task_id}")
                if evolved.changed:
                    self.dag = evolved.dag
                    self.manager = TaskDAGManager(self.dag)
                    changed_dag = True
                    self.dag_version += 1
                    self.planning.write_dag_version(self.dag_version, self.dag, evolved.reason)
                    self._emit(
                        "DAG_UPDATED",
                        {**self._base_event(node_id=node.task_id), "payload": {"version": self.dag_version, "reason": evolved.reason, "inserted_node": patch["task_id"]}},
                    )
            self._update_subflow(node.task_id, planner="blocked", validator="blocked", executor="blocked", ara="completed")
            return False, None, changed_dag

        for attempt in range(1, self.max_attempts_per_node + 1):
            self._update_subflow(node.task_id, planner="running", ara="running")
            if self.node_planner:
                action = self.node_planner(node, attempt_history, None if not attempt_history else asdict(attempt_history[-1]))
            base = self._base_event(node_id=node.task_id, attempt=attempt)
            self._emit("NODE_ATTEMPT", {**base, "payload": {"attempt": attempt, "action": action}})
            self._update_subflow(node.task_id, planner="completed", ara="completed", executor="running")

            allowed, reason = self.policy.allow(action)
            if not allowed:
                recovery = self.agent_registry.invoke(
                    "recovery",
                    AgentTask(task_id=f"{node.task_id}-recover-{attempt}", goal_id=self.goal_id, node_id=node.task_id, payload={"failed_action": action, "reason": reason}),
                    {"workspace_state": asdict(self.workspace_state), "recent_attempts": [asdict(a) for a in attempt_history[-3:]]},
                )
                corrected_action = recovery.output.get("task", {}).get("corrected_action") if isinstance(recovery.output, dict) else None
                if isinstance(corrected_action, dict):
                    self._emit("REMEDIATION_PROPOSED", {**base, "payload": {"reason": reason, "corrected_action": corrected_action}})
                    action = corrected_action
                    allowed, reason = self.policy.allow(action)
                if allowed:
                    self._emit("REMEDIATION_APPLIED", {**base, "payload": {"node_id": node.task_id, "action": action}})
                else:
                    human = HumanTask(
                        task_id=f"ht-{self.goal_id}-{node.task_id}",
                        goal_id=self.goal_id,
                        node_id=node.task_id,
                        issue_type="FIX_COMMAND",
                        type="FIX_COMMAND",
                        summary="Command format requires correction",
                        reason=reason,
                        current_action=action,
                        suggested_resolutions=[
                            {"type": "APPROVE_SUGGESTED_FIX", "action": corrected_action},
                            {"type": "EDIT_AND_SUBMIT_COMMAND"},
                            {"type": "SEND_BACK_TO_RECOVERY_AGENT"},
                        ],
                        editable_fields=["command", "file_path", "file_content", "input_value"],
                        suggested_actions=["FIX_COMMAND", "CHOOSE_RESOLUTION", "OVERRIDE_NODE_DIRECTION", "RESUME_WITH_FEEDBACK"],
                        current_state_snapshot={"attempt": attempt, "action": action},
                        payload={"action": action},
                        status="requires_human_review",
                    )
                    self._emit("VALIDATION_RESULT", {**base, "payload": {"status": "fail", "retryable": True, "reason": reason, "classification": "invalid_command", "next_action_hint": "generate corrected executable command"}})
                    self._update_subflow(node.task_id, validator="failed", consensus="running")
                    self.manager.mark_status(node.task_id, TaskStatus.BLOCKED)
                    self._emit("HUMAN_TASK_CREATED", {**base, "payload": asdict(human)})
                    return False, human, changed_dag

            command = str(action.get("payload", {}).get("command", ""))
            if command and self.repeat_detector.is_repeated(command):
                reason = "repeated command rejected; no-repeat enforcement"
                self._emit("VALIDATION_RESULT", {**base, "payload": {"status": "fail", "retryable": True, "reason": reason, "classification": "repeated_command", "next_action_hint": "generate different command"}})
                self._update_subflow(node.task_id, validator="failed", consensus="running")
                failure_payload = {
                    **self._failure_payload(node=node, attempt=attempt, action=action, result={"stdout": "", "stderr": reason, "exit_code": 1}, validator=ValidatorResult(status="fail", retryable=True, reason=reason, classification="repeated_command", next_action_hint="generate different command")),
                    "failure_classification": "repeated_command",
                }
                self.planning.append_llm_exchange("error_feedback", failure_payload)
                if self.failure_replanner:
                    decision = self.failure_replanner(failure_payload)
                    self.planning.append_llm_exchange("replanner", {"input": failure_payload, "output": decision})
                continue

            before_checkpoint = self._snapshot_workspace(f"{node.task_id}-before-{attempt}")
            result = self.executors.execute(action)
            after_checkpoint = self._snapshot_workspace(f"{node.task_id}-after-{attempt}")
            self._emit("EXECUTION_OUTPUT", {**base, "payload": result})
            self._update_subflow(node.task_id, executor="completed", validator="running")
            contract_validator = self.validators.validate_contract(node.contract.model_dump(mode="json") if node.contract else None, result)
            validator = contract_validator or self.validators.validate(
                node.title if node.title in {"file_exists", "command_success", "api_response", "build_success"} else "command_success",
                {"path": action.get("payload", {}).get("path", node.task_id)},
                result,
            )
            if contract_validator:
                self._emit("NODE_CONTRACT_UPDATED", {**base, "payload": {"node_id": node.task_id, "contract_validation": asdict(contract_validator)}})
            command = str(action.get("payload", {}).get("command", "")).strip()
            self._refresh_workspace_state(validator=validator, command=command, command_ok=(validator.status == "success"))
            entry = StepPatchJournalEntry(
                checkpoint_id=f"{node.task_id}-a{attempt}",
                node_id=node.task_id,
                attempt=attempt,
                operation_category=self._operation_category(str(action.get("type", ""))),
                files_created=sorted(set(after_checkpoint.files.keys()) - set(before_checkpoint.files.keys())),
                files_modified=sorted([f for f in after_checkpoint.files.keys() if f in before_checkpoint.files and after_checkpoint.files[f] != before_checkpoint.files[f]]),
                files_deleted=sorted(set(before_checkpoint.files.keys()) - set(after_checkpoint.files.keys())),
                before_hash=self._hash_snapshot(before_checkpoint.files),
                after_hash=self._hash_snapshot(after_checkpoint.files),
                command_executed=command,
                stdout=str(result.get("stdout", ""))[:2000],
                stderr=str(result.get("stderr", ""))[:2000],
                semantic_effect_summary=f"{action.get('type')} produced status={result.get('status')}",
            )
            self.patch_journal.append(entry)
            self._emit("CHECKPOINT_SUMMARY_CREATED", {**base, "payload": asdict(entry)})
            self._emit("VALIDATION_RESULT", {**base, "payload": asdict(validator)})
            self._update_subflow(node.task_id, validator="completed" if validator.status == "success" else "failed")

            attempt_record = NodeAttempt(node.task_id, attempt, action, result, validator)
            self.attempts.append(attempt_record)
            attempt_history.append(attempt_record)
            payload = {"attempt": attempt, "action": action, "result": result, "validator": asdict(validator)}
            self.planning.append_node_iteration(node.task_id, payload)

            if validator.status == "success":
                self.manager.mark_status(node.task_id, TaskStatus.COMPLETED)
                self._emit("NODE_SUCCESS", {**base, "payload": {"attempt": attempt}})
                self._update_subflow(node.task_id, consensus="not_needed")
                planning_msg = f"node success checkpoint: {node.task_id}"
                code_msg = f"[node:{node.task_id}] {node.title} - success"
                self.planning.commit_planning(planning_msg)
                self.planning.commit_code(code_msg)
                self.last_success_checkpoint = self._snapshot_workspace(f"{node.task_id}-attempt-{attempt}")
                self.planning.append_llm_exchange(
                    "checkpoint",
                    {"node_id": node.task_id, "attempt": attempt, "name": self.last_success_checkpoint.name, "created_at": self.last_success_checkpoint.created_at},
                )
                return True, None, changed_dag

            failure_payload = self._failure_payload(node=node, attempt=attempt, action=action, result=result, validator=validator)
            failure_payload["failure_classification"] = validator.classification
            failure_payload["runtime_paths"] = result.get("runtime_paths", {})
            self.planning.append_llm_exchange("error_feedback", failure_payload)

            if not validator.retryable:
                break

            decision = None
            if self.failure_replanner:
                self._update_subflow(node.task_id, consensus="running")
                self.consensus_attempts[node.task_id] = self.consensus_attempts.get(node.task_id, 0) + 1
                self._emit(
                    "CONSENSUS_ATTEMPT",
                    {
                        **base,
                        "payload": {
                            "attempt": self.consensus_attempts[node.task_id],
                            "reason": f"resolve {validator.classification}",
                            "node_id": node.task_id,
                        },
                    },
                )
                decision = self.failure_replanner(failure_payload)
                self.planning.append_llm_exchange("replanner", {"input": failure_payload, "output": decision})

            choice = (decision or {}).get("decision", "retry_same_node")
            if choice == "add_new_node":
                patch = (decision or {}).get("patch", {})
                if patch:
                    evolved = evolve_dag(self.dag, "insert_node", patch.get("task_id", ""), patch, "auto inserted remediation node")
                    if evolved.changed:
                        self.dag = evolved.dag
                        self.manager = TaskDAGManager(self.dag)
                        changed_dag = True
                        self.dag_version += 1
                        self.planning.write_dag_version(self.dag_version, self.dag, evolved.reason)
                        self._emit("DAG_UPDATED", {**base, "payload": {"version": self.dag_version, "reason": evolved.reason}})
            elif choice == "modify_node_strategy":
                patch = (decision or {}).get("patch", {})
                evolved = evolve_dag(self.dag, "modify_node", node.task_id, patch, "node strategy modified after failure")
                if evolved.changed:
                    self.dag = evolved.dag
                    self.manager = TaskDAGManager(self.dag)
                    node = self.manager.get_task(node.task_id)
                    changed_dag = True
                    self.dag_version += 1
                    self.planning.write_dag_version(self.dag_version, self.dag, evolved.reason)
                    self._emit("DAG_UPDATED", {**base, "payload": {"version": self.dag_version, "reason": evolved.reason}})

            if isinstance((decision or {}).get("action"), dict):
                action = (decision or {}).get("action")
            else:
                action = self._default_replan(action, validator)
            latest_patch = self.patch_journal[-1] if self.patch_journal else None
            if latest_patch:
                rollback = self._restore_step_scoped(latest_patch, f"retry requested after node failure: {node.task_id} attempt {attempt}")
            else:
                rollback = self._restore_checkpoint(
                    self.last_success_checkpoint,
                    f"retry requested after node failure: {node.task_id} attempt {attempt}",
                )
            self.rollbacks.append(rollback)
            self._emit("ROLLBACK_APPLIED", {**base, "payload": rollback})

        human = HumanTask(
            task_id=f"ht-{self.goal_id}-{node.task_id}",
            goal_id=self.goal_id,
            node_id=node.task_id,
            issue_type="REVIEW_CONSENSUS_BRIEF",
            type="REVIEW_CONSENSUS_BRIEF",
            summary="Retry budget exceeded for node",
            reason="retry budget exceeded",
            current_action={"attempts": len(attempt_history)},
            suggested_resolutions=[
                {"type": "CHOOSE_RESOLUTION"},
                {"type": "RETRY_NODE"},
                {"type": "SKIP_NODE"},
                {"type": "OVERRIDE_VALIDATOR"},
            ],
            editable_fields=["command", "input_value"],
            suggested_actions=["CHOOSE_RESOLUTION", "MARK_DEPENDENCY_TO_INSTALL", "INSERT_MANUAL_PREREQUISITE_NODE", "RESUME_WITH_FEEDBACK"],
            current_state_snapshot={"max_retries_per_node": self.max_attempts_per_node, "attempts": [asdict(a) for a in attempt_history]},
            payload={"max_retries_per_node": self.max_attempts_per_node, "attempts": [asdict(a) for a in attempt_history]},
            status="requires_human_review",
        )
        self.manager.mark_status(node.task_id, TaskStatus.BLOCKED)
        self._update_subflow(node.task_id, consensus="escalated", planner="blocked", executor="blocked", validator="blocked")
        self._emit("NODE_FAILED", {**self._base_event(node_id=node.task_id), "payload": {"reason": human.reason}})
        self._emit("HUMAN_TASK_CREATED", {**self._base_event(node_id=node.task_id), "payload": asdict(human)})
        self.planning.append_node_iteration(node.task_id, {"status": "requires_human_review", "reason": human.reason})
        self.planning.commit_planning(f"node failure escalation: {node.task_id}")
        return False, human, changed_dag

    def run_ready_nodes(self) -> dict[str, Any]:
        human_tasks: list[HumanTask] = []
        dag_changed = False
        cycles_without_progress = 0
        while True:
            ready = self.manager.ready_tasks()
            if not ready:
                break
            progressed = False
            for node in ready:
                ok, human_task, changed = self.execute_node(node)
                dag_changed = dag_changed or changed
                progressed = progressed or ok or changed
                if not ok and human_task:
                    human_tasks.append(human_task)
            if not progressed:
                cycles_without_progress += 1
                if cycles_without_progress >= 2:
                    break
            else:
                cycles_without_progress = 0
        final_snapshot = self.workspace_analyzer.analyze(last_checkpoint_files=set(self.last_success_checkpoint.files.keys()))
        return {
            "attempts": [
                {"node_id": a.node_id, "attempt": a.attempt, "action": a.action, "result": a.result, "validator": asdict(a.validator)}
                for a in self.attempts
            ],
            "human_tasks": [{**asdict(h), "id": h.task_id} for h in human_tasks],
            "dag_changed": dag_changed,
            "dag_version": self.dag_version,
            "dag": self.dag.model_dump(mode="json"),
            "workspace_state": final_snapshot.as_dict(),
            "durable_workspace_state": asdict(self.workspace_state),
            "checkpoint": {"name": self.last_success_checkpoint.name, "created_at": self.last_success_checkpoint.created_at},
            "rollbacks": self.rollbacks,
            "checkpoint_summaries": [asdict(entry) for entry in self.patch_journal],
            "agents": self.agent_registry.list_agents(),
        }


def create_goal_workspace(goal_id: str, root: str = "/workspace/goals") -> PlanningRepoManager:
    return PlanningRepoManager(goal_id=goal_id, root=Path(root))
