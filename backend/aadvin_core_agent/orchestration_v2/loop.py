from __future__ import annotations

import asyncio
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from aadvin_core_agent.orchestration_v2.dependency_graph import compute_ready_tasks
from aadvin_core_agent.orchestration_v2.execution_binding import ExecutionBinding
from aadvin_core_agent.orchestration_v2.leases import LeaseService
from aadvin_core_agent.orchestration_v2.orchestrator_service import OrchestratorService
from aadvin_core_agent.persistence.factory_models import FactoryTaskRecord


@dataclass(slots=True)
class LoopSummary:
    run_id: str
    completed: int
    failed: int
    pending: int


class OrchestratorLoop:
    def __init__(
        self,
        *,
        session_factory: sessionmaker,
        orchestrator: OrchestratorService,
        lease_service: LeaseService,
        execution_binding: ExecutionBinding,
        tick_interval_seconds: float = 0.25,
    ) -> None:
        self.session_factory = session_factory
        self.orchestrator = orchestrator
        self.lease_service = lease_service
        self.execution_binding = execution_binding
        self.tick_interval_seconds = tick_interval_seconds

    async def run_until_complete(self, run_id: str, workspace_root: str, project_id: str) -> LoopSummary:
        while True:
            await self.tick(run_id=run_id, workspace_root=workspace_root, project_id=project_id)
            with self.session_factory() as db:
                tasks = db.execute(select(FactoryTaskRecord).where(FactoryTaskRecord.goal_run_id == run_id)).scalars().all()
            if tasks and all(t.status in {"completed", "failed", "cancelled", "invalidated"} for t in tasks):
                break
            await asyncio.sleep(self.tick_interval_seconds)

        with self.session_factory() as db:
            tasks = db.execute(select(FactoryTaskRecord).where(FactoryTaskRecord.goal_run_id == run_id)).scalars().all()
        return LoopSummary(
            run_id=run_id,
            completed=sum(1 for t in tasks if t.status == "completed"),
            failed=sum(1 for t in tasks if t.status == "failed"),
            pending=sum(1 for t in tasks if t.status not in {"completed", "failed", "cancelled", "invalidated"}),
        )

    async def tick(self, *, run_id: str, workspace_root: str, project_id: str) -> None:
        with self.session_factory() as db:
            self.lease_service.expire_and_requeue(db, run_id)
            for task in compute_ready_tasks(db, run_id):
                self.orchestrator.transition_task(db, task.id, "ready")
            assigned = self.orchestrator.assign_next(db, run_id)
            db.commit()

        if not assigned:
            return

        with self.session_factory() as db:
            task = db.get(FactoryTaskRecord, assigned["task_id"])
            if task is None:
                return
            self.orchestrator.transition_task(db, task.id, "running")
            db.commit()

            result = await self.execution_binding.execute_task(
                db,
                workspace_root=workspace_root,
                project_id=project_id,
                run_id=run_id,
                task=task,
            )
            self.orchestrator.complete_task(db, task, result.status)
            db.commit()
