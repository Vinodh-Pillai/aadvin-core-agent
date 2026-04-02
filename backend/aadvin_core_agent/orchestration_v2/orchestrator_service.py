"""Factory orchestration service with lifecycle-enforced transitions."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from aadvin_core_agent.domain.models import TaskState
from aadvin_core_agent.orchestration_v2.agent_pool import AgentPool, ScoreScheduler, TaskEnvelope
from aadvin_core_agent.orchestration_v2.leases import LeaseService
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
    def __init__(self, scheduler: ScoreScheduler, pool: AgentPool, lifecycle: TaskLifecycleService, lease_service: LeaseService | None = None) -> None:
        self.scheduler = scheduler
        self.pool = pool
        self.lifecycle = lifecycle
        self.lease_service = lease_service or LeaseService()

    def transition_task(self, db: Session, task_id: str, target: str) -> FactoryTaskRecord:
        task = db.get(FactoryTaskRecord, task_id)
        if task is None:
            raise ValueError(f"Task not found: {task_id}")
        next_state = self.lifecycle.transition(TaskState(task.status), TaskState(target))
        task.status = next_state.value
        return task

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
        self.transition_task(db, task.id, "queued")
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
        self.lease_service.assign_with_lease(db, task_id=task.id, agent_id=decision.agent_id, run_id=run_id)
        db.add(FactoryEventRecord(project_id=task.project_id, goal_run_id=task.goal_run_id, task_id=task.id, event_type="task.assigned", payload_json={"agent_id": decision.agent_id, "score": decision.score, "rationale": decision.rationale}))
        return {"task_id": task.id, "agent_id": decision.agent_id, "score": decision.score, "rationale": decision.rationale}

    def complete_task(self, db: Session, task: FactoryTaskRecord, execution_status: str) -> FactoryTaskRecord:
        if execution_status == "waiting_approval":
            self.transition_task(db, task.id, "waiting_approval")
        else:
            self.transition_task(db, task.id, "validating")
            if execution_status == "completed":
                self.transition_task(db, task.id, "completed")
            else:
                task.retry_count += 1
                if task.retry_count > task.max_retries:
                    self.transition_task(db, task.id, "failed")
                else:
                    self.transition_task(db, task.id, "retrying")
                    self.transition_task(db, task.id, "ready")
        self.lease_service.release(db, task.id)
        return task
