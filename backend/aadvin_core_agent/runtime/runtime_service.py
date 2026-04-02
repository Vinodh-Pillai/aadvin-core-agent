"""Runtime service routing all execution through sessions, permission, and tools."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aadvin_core_agent.contracts.event_envelope import EventEnvelope
from aadvin_core_agent.events.event_store import EventStore
from aadvin_core_agent.runtime.permission_engine import PermissionEngine
from aadvin_core_agent.runtime.persistent_shell import PersistentShellManager
from aadvin_core_agent.runtime.tooling import ToolExecutor


@dataclass(slots=True)
class RuntimeExecutionResult:
    status: str
    output: dict[str, Any]
    session_id: str


class RuntimeService:
    def __init__(self, shell_manager: PersistentShellManager, tool_executor: ToolExecutor, permission_engine: PermissionEngine, event_store: EventStore) -> None:
        self.shell_manager = shell_manager
        self.tool_executor = tool_executor
        self.permission_engine = permission_engine
        self.event_store = event_store

    async def ensure_session(self, workspace_root: str, session_id: str | None = None) -> str:
        if session_id and session_id in self.shell_manager.sessions:
            return session_id
        return await self.shell_manager.create_session(workspace_root=workspace_root)

    async def execute_shell(
        self,
        *,
        workspace_root: str,
        command: str,
        project_id: str,
        run_id: str,
        task_id: str | None = None,
        session_id: str | None = None,
    ) -> RuntimeExecutionResult:
        decision = self.permission_engine.evaluate_command(command)
        if decision.decision.value == "deny":
            self.event_store.append(
                EventEnvelope(
                    source="runtime.permission",
                    event_type="permission.denied",
                    severity="error",
                    project_id=project_id,
                    run_id=run_id,
                    task_id=task_id,
                    payload={"reason": decision.reason, "command": command},
                )
            )
            return RuntimeExecutionResult(status="denied", output={"reason": decision.reason}, session_id=session_id or "")

        if decision.decision.value == "require_human":
            self.event_store.append(
                EventEnvelope(
                    source="runtime.permission",
                    event_type="permission.requested",
                    severity="warning",
                    project_id=project_id,
                    run_id=run_id,
                    task_id=task_id,
                    session_id=session_id,
                    payload={"reason": decision.reason, "command": command, "request_type": decision.request_type, "options": decision.options or {}},
                )
            )
            return RuntimeExecutionResult(status="waiting_approval", output={"reason": decision.reason}, session_id=session_id or "")

        resolved_session_id = await self.ensure_session(workspace_root, session_id=session_id)
        self.event_store.append(EventEnvelope(source="runtime.shell", event_type="runtime.command.started", project_id=project_id, run_id=run_id, task_id=task_id, session_id=resolved_session_id, payload={"command": command}))
        invocation = await self.shell_manager.execute(resolved_session_id, command=command, task_id=task_id)
        transcript = self.shell_manager.transcript(resolved_session_id)
        self.event_store.append(
            EventEnvelope(
                source="runtime.shell",
                event_type="runtime.command.finished",
                project_id=project_id,
                run_id=run_id,
                task_id=task_id,
                session_id=resolved_session_id,
                severity="error" if invocation.status != "completed" else "info",
                payload={
                    "invocation_id": invocation.id,
                    "status": invocation.status,
                    "exit_code": invocation.exit_code,
                    "transcript_entries": len(transcript),
                },
            )
        )
        return RuntimeExecutionResult(status=invocation.status, output={"invocation_id": invocation.id, "exit_code": invocation.exit_code, "transcript": transcript}, session_id=resolved_session_id)

    def execute_tool(self, tool_name: str, payload: dict[str, Any], *, project_id: str, run_id: str, task_id: str | None = None, session_id: str | None = None) -> RuntimeExecutionResult:
        invocation = self.tool_executor.execute(tool_name, payload)
        self.event_store.append(
            EventEnvelope(
                source="runtime.tool",
                event_type="runtime.tool.invoked",
                project_id=project_id,
                run_id=run_id,
                task_id=task_id,
                session_id=session_id,
                severity="error" if invocation.status in {"failed", "denied"} else "info",
                payload={"tool": tool_name, "status": invocation.status, "error": invocation.error},
            )
        )
        return RuntimeExecutionResult(status=invocation.status, output={"result": invocation.result, "error": invocation.error}, session_id=session_id or "")
