"""Universal runtime service used by orchestration execution binding."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import sessionmaker

from aadvin_core_agent.contracts.event_envelope import EventEnvelope
from aadvin_core_agent.events.event_store import EventStore
from aadvin_core_agent.persistence.factory_models import ArtifactRecord, EvidenceRecord
from aadvin_core_agent.runtime.permission_engine import PermissionEngine
from aadvin_core_agent.runtime.persistent_shell import PersistentShellManager
from aadvin_core_agent.runtime.tooling import ToolExecutor
from aadvin_core_agent.runtime.workspace_backend import HostWorkspaceBackend


@dataclass(slots=True)
class RuntimeExecutionResult:
    status: str
    output: dict[str, Any]
    session_id: str


class RuntimeService:
    def __init__(
        self,
        shell_manager: PersistentShellManager,
        tool_executor: ToolExecutor,
        permission_engine: PermissionEngine,
        event_store: EventStore,
        workspace_backend: HostWorkspaceBackend | None = None,
        session_factory: sessionmaker | None = None,
    ) -> None:
        self.shell_manager = shell_manager
        self.tool_executor = tool_executor
        self.permission_engine = permission_engine
        self.event_store = event_store
        self.workspace_backend = workspace_backend or HostWorkspaceBackend()
        self.session_factory = session_factory

    async def ensure_session(self, workspace_root: str, session_id: str | None = None) -> str:
        if session_id and session_id in self.shell_manager.sessions:
            return session_id
        return await self.shell_manager.create_session(workspace_root=workspace_root)

    def _append_event(self, envelope: EventEnvelope) -> None:
        self.event_store.append(envelope)

    def _persist_artifact_evidence(self, *, project_id: str, run_id: str, task_id: str | None, name: str, payload: dict[str, Any]) -> None:
        if self.session_factory is None:
            return
        content = str(payload)
        artifact_id = f"artifact-{uuid.uuid4().hex[:10]}"
        with self.session_factory() as db:
            db.add(
                ArtifactRecord(
                    id=artifact_id,
                    project_id=project_id,
                    goal_run_id=run_id,
                    producer_task_id=task_id,
                    artifact_type=name,
                    title=name,
                    description="runtime output",
                    storage_uri=f"inline://{artifact_id}",
                    content_hash=hashlib.sha256(content.encode()).hexdigest(),
                    metadata_json=payload,
                )
            )
            if name.startswith("runtime.command"):
                db.add(
                    EvidenceRecord(
                        id=f"ev-{uuid.uuid4().hex[:12]}",
                        project_id=project_id,
                        goal_run_id=run_id,
                        task_id=task_id or "",
                        evidence_type="execution",
                        status="passed" if payload.get("exit_code", 1) == 0 else "failed",
                        source_artifact_id=artifact_id,
                        validator_name="runtime_service",
                        summary=f"command exit {payload.get('exit_code')}",
                        machine_readable_payload_json=payload,
                    )
                )
            db.commit()

    async def execute_shell(self, *, workspace_root: str, command: str, project_id: str, run_id: str, task_id: str | None = None, session_id: str | None = None) -> RuntimeExecutionResult:
        decision = self.permission_engine.evaluate_command(command)
        if decision.decision.value != "allow":
            event_type = "permission.denied" if decision.decision.value == "deny" else "permission.requested"
            self._append_event(EventEnvelope(source="runtime.permission", event_type=event_type, severity="warning", project_id=project_id, run_id=run_id, task_id=task_id, payload={"reason": decision.reason, "command": command, "request_type": decision.request_type, "options": decision.options or {}, "tier": decision.blast_radius_tier}))
            status = "denied" if decision.decision.value == "deny" else "waiting_approval"
            return RuntimeExecutionResult(status=status, output={"reason": decision.reason}, session_id=session_id or "")

        resolved_session_id = await self.ensure_session(workspace_root, session_id=session_id)
        self._append_event(EventEnvelope(source="runtime.shell", event_type="runtime.command.started", project_id=project_id, run_id=run_id, task_id=task_id, session_id=resolved_session_id, payload={"command": command}))
        invocation = await self.shell_manager.execute(resolved_session_id, command=command, task_id=task_id)
        transcript = self.shell_manager.transcript(resolved_session_id)
        payload = {
            "invocation_id": invocation.id,
            "status": invocation.status,
            "exit_code": invocation.exit_code,
            "transcript_entries": len(transcript),
            "stdout": transcript[-1]["stdout"] if transcript else "",
            "stderr": transcript[-1]["stderr"] if transcript else "",
        }
        self._append_event(EventEnvelope(source="runtime.shell", event_type="runtime.command.finished", project_id=project_id, run_id=run_id, task_id=task_id, session_id=resolved_session_id, severity="error" if invocation.status != "completed" else "info", payload=payload))
        self._persist_artifact_evidence(project_id=project_id, run_id=run_id, task_id=task_id, name="runtime.command.finished", payload=payload)
        return RuntimeExecutionResult(status=invocation.status, output={"invocation_id": invocation.id, "exit_code": invocation.exit_code, "transcript": transcript}, session_id=resolved_session_id)

    def execute_tool(self, tool_name: str, payload: dict[str, Any], *, project_id: str, run_id: str, task_id: str | None = None, session_id: str | None = None) -> RuntimeExecutionResult:
        invocation = self.tool_executor.execute(tool_name, payload)
        event_payload = {"tool": tool_name, "status": invocation.status, "error": invocation.error, "result": invocation.result}
        self._append_event(EventEnvelope(source="runtime.tool", event_type="runtime.tool.invoked", project_id=project_id, run_id=run_id, task_id=task_id, session_id=session_id, severity="error" if invocation.status in {"failed", "denied"} else "info", payload=event_payload))
        self._persist_artifact_evidence(project_id=project_id, run_id=run_id, task_id=task_id, name="runtime.tool.invoked", payload=event_payload)
        return RuntimeExecutionResult(status=invocation.status, output={"result": invocation.result, "error": invocation.error}, session_id=session_id or "")
