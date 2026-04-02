from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from aadvin_core_agent.persistence.factory_models import FactoryTaskDependencyRecord, FactoryTaskRecord

TERMINAL_STATES = {"completed", "invalidated", "cancelled", "failed"}


def compute_ready_tasks(db: Session, run_id: str) -> list[FactoryTaskRecord]:
    queued = db.execute(
        select(FactoryTaskRecord).where(
            FactoryTaskRecord.goal_run_id == run_id,
            FactoryTaskRecord.status == "queued",
        )
    ).scalars().all()
    if not queued:
        return []

    task_ids = [t.id for t in queued]
    deps = db.execute(
        select(FactoryTaskDependencyRecord).where(
            FactoryTaskDependencyRecord.task_id.in_(task_ids),
            FactoryTaskDependencyRecord.dependency_type == "hard",
        )
    ).scalars().all()
    deps_by_task: dict[str, list[str]] = {}
    for dep in deps:
        deps_by_task.setdefault(dep.task_id, []).append(dep.depends_on_task_id)

    dep_ids = sorted({d.depends_on_task_id for d in deps})
    dep_status: dict[str, str] = {}
    if dep_ids:
        dep_rows = db.execute(select(FactoryTaskRecord.id, FactoryTaskRecord.status).where(FactoryTaskRecord.id.in_(dep_ids))).all()
        dep_status = {row[0]: row[1] for row in dep_rows}

    ready: list[FactoryTaskRecord] = []
    for task in queued:
        hard_deps = deps_by_task.get(task.id, [])
        if all(dep_status.get(dep_id) == "completed" for dep_id in hard_deps):
            ready.append(task)
    return ready
