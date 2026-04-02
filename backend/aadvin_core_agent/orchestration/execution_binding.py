from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from aadvin_core_agent.runtime.runtime_service import RuntimeService


@dataclass(slots=True)
class ExecutionBindingResult:
    status: str
    payload: dict[str, Any]


class ExecutionBinding:
    def __init__(self, runtime_service: RuntimeService) -> None:
        self.runtime_service = runtime_service

    async def execute_task(self, db: Session, *, workspace_root: str, project_id: str, run_id: str, task: Any) -> ExecutionBindingResult:
        payload = task.input_payload_json or {}
        if "delegate_agent_id" in payload:
            return ExecutionBindingResult(
                status="completed",
                payload={"delegated": True, "agent_id": payload["delegate_agent_id"], "task_id": task.id},
            )

        command = str(payload.get("command") or "echo noop")
        result = await self.runtime_service.execute_shell(
            workspace_root=workspace_root,
            command=command,
            project_id=project_id,
            run_id=run_id,
            task_id=task.id,
        )
        return ExecutionBindingResult(status=result.status, payload=result.output)
