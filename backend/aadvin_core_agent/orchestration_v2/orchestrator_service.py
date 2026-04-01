"""Phase 2 orchestration kernel service (baseline)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from aadvin_core_agent.orchestration_v2.agent_pool import AgentPool, ScoreScheduler, TaskEnvelope
from aadvin_core_agent.orchestration_v2.task_lifecycle import TaskLifecycleService
from aadvin_core_agent.persistence.factory_models import FactoryEventRecord, FactoryTaskDependencyRecord, FactoryTaskRecord


@dataclass(slots=True)
class TaskCreateInput:
    project_id: str
    goal_run_id: str
    team_id: str
    task_type: str
    title: str
    description: str
    depends_on: list[str]
    required_capabilities: set[str]


class OrchestratorService:
    def __init__(self, scheduler: ScoreScheduler, pool: AgentPool, lifecycle: TaskLifecycleService) -> None:
        self.scheduler = scheduler
        self.pool = pool
        self.lifecycle = lifecycle

    def create_task(self, db: Session, payload: TaskCreateInput) -> FactoryTaskRecord:
        task = FactoryTaskRecord(
            id=f"task-{uuid.uuid4().hex[:10]}",
            project_id=payload.project_id,
            goal_run_id=payload.goal_run_id,
            team_id=payload.team_id,
            type=payload.task_type,
            subtype="",
            title=payload.title,
            description=payload.description,
            status="draft",
            input_payload_json={"required_capabilities": sorted(payload.required_capabilities)},
        )
        db.add(task)
        db.flush()
        for dep in payload.depends_on:
            db.add(FactoryTaskDependencyRecord(task_id=task.id, depends_on_task_id=dep, dependency_type="hard"))
        db.add(FactoryEventRecord(project_id=payload.project_id, goal_run_id=payload.goal_run_id, task_id=task.id, event_type="task.created", payload_json={"title": task.title}))
        db.commit()
        return task

    def ready_task(self, db: Session, task_id: str) -> FactoryTaskRecord:
        task = db.get(FactoryTaskRecord, task_id)
        assert task is not None
        task.status = "queued"
        task.status = "ready"
        db.add(FactoryEventRecord(project_id=task.project_id, goal_run_id=task.goal_run_id, task_id=task.id, event_type="task.state_changed", payload_json={"status": task.status}))
        db.commit()
        return task

    def assign_next(self, db: Session, run_id: str) -> dict[str, Any] | None:
        stmt = select(FactoryTaskRecord).where(FactoryTaskRecord.goal_run_id == run_id, FactoryTaskRecord.status == "ready").order_by(FactoryTaskRecord.priority.asc())
        task = db.execute(stmt).scalars().first()
        if task is None:
            return None
        decision = self.scheduler.select(
            TaskEnvelope(
                id=task.id,
                task_type=task.type,
                required_capabilities=set(task.input_payload_json.get("required_capabilities", [])),
                complexity_score=task.complexity_score,
                uncertainty_score=task.uncertainty_score,
            ),
            self.pool.list_available(),
        )
        task.assigned_agent_id = decision.agent_id
        task.status = "assigned"
        db.add(FactoryEventRecord(project_id=task.project_id, goal_run_id=task.goal_run_id, task_id=task.id, event_type="task.assigned", payload_json={"agent_id": decision.agent_id, "score": decision.score, "rationale": decision.rationale}))
        db.commit()
        return {"task_id": task.id, "agent_id": decision.agent_id, "score": decision.score, "rationale": decision.rationale}
