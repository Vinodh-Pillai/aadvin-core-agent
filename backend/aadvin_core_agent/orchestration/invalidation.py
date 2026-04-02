from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from aadvin_core_agent.persistence.factory_models import FactoryTaskDependencyRecord, FactoryTaskRecord


def invalidate_downstream(db: Session, root_task_id: str) -> list[str]:
    to_visit = [root_task_id]
    invalidated: list[str] = []
    while to_visit:
        current = to_visit.pop(0)
        dependents = db.execute(
            select(FactoryTaskDependencyRecord.task_id).where(FactoryTaskDependencyRecord.depends_on_task_id == current)
        ).scalars().all()
        for dep_task_id in dependents:
            task = db.get(FactoryTaskRecord, dep_task_id)
            if task is None or task.status == "invalidated":
                continue
            task.status = "invalidated"
            invalidated.append(dep_task_id)
            to_visit.append(dep_task_id)
    db.flush()
    return invalidated
