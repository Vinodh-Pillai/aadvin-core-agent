from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from aadvin_core_agent.persistence.factory_models import FactoryTaskLeaseRecord, FactoryTaskRecord


class LeaseService:
    def __init__(self, heartbeat_seconds: int = 15, lease_seconds: int = 60) -> None:
        self.heartbeat_seconds = heartbeat_seconds
        self.lease_seconds = lease_seconds

    def assign_with_lease(self, db: Session, *, task_id: str, agent_id: str, run_id: str) -> FactoryTaskLeaseRecord:
        task = db.get(FactoryTaskRecord, task_id)
        if task is None:
            raise ValueError("Task does not exist")
        if task.status != "ready":
            raise ValueError("Task must be READY before assignment")

        active = db.execute(
            select(FactoryTaskLeaseRecord).where(
                FactoryTaskLeaseRecord.task_id == task_id,
                FactoryTaskLeaseRecord.status == "active",
            )
        ).scalars().first()
        if active is not None:
            raise ValueError("Task already has active lease")

        now = datetime.utcnow()
        lease = FactoryTaskLeaseRecord(
            lease_id=f"lease-{uuid.uuid4().hex[:12]}",
            task_id=task_id,
            agent_id=agent_id,
            run_id=run_id,
            expires_at=now + timedelta(seconds=self.lease_seconds),
            heartbeat_at=now,
            status="active",
        )
        db.add(lease)
        task.status = "assigned"
        task.assigned_agent_id = agent_id
        db.flush()
        return lease

    def heartbeat(self, db: Session, lease_id: str) -> FactoryTaskLeaseRecord | None:
        lease = db.get(FactoryTaskLeaseRecord, lease_id)
        if lease is None or lease.status != "active":
            return None
        now = datetime.utcnow()
        lease.heartbeat_at = now
        lease.expires_at = now + timedelta(seconds=self.lease_seconds)
        db.flush()
        return lease

    def expire_and_requeue(self, db: Session, run_id: str) -> list[str]:
        now = datetime.utcnow()
        expired = db.execute(
            select(FactoryTaskLeaseRecord).where(
                FactoryTaskLeaseRecord.run_id == run_id,
                FactoryTaskLeaseRecord.status == "active",
                FactoryTaskLeaseRecord.expires_at < now,
            )
        ).scalars().all()
        moved: list[str] = []
        for lease in expired:
            lease.status = "expired"
            task = db.get(FactoryTaskRecord, lease.task_id)
            if task is None:
                continue
            task.assigned_agent_id = None
            if task.retry_count >= task.max_retries:
                task.status = "retrying"
            else:
                task.status = "ready"
            moved.append(task.id)
        db.flush()
        return moved

    def release(self, db: Session, task_id: str) -> None:
        db.execute(
            FactoryTaskLeaseRecord.__table__.update()
            .where(and_(FactoryTaskLeaseRecord.task_id == task_id, FactoryTaskLeaseRecord.status == "active"))
            .values(status="released")
        )
        db.flush()
