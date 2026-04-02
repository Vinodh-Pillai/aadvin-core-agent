"""Unified event persistence and pubsub for factory runtime state."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from aadvin_core_agent.contracts.event_envelope import EventEnvelope
from aadvin_core_agent.persistence.factory_models import UnifiedEventRecord


class EventStore:
    def __init__(self, session_factory: sessionmaker):
        self._session_factory = session_factory
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

    def append(self, envelope: EventEnvelope) -> dict[str, Any]:
        payload = envelope.as_dict()
        with self._session_factory() as db:
            db.add(
                UnifiedEventRecord(
                    id=payload["event_id"],
                    timestamp=payload["timestamp"],
                    source=payload["source"],
                    project_id=payload["project_id"],
                    run_id=payload["run_id"],
                    task_id=payload["task_id"],
                    agent_id=payload["agent_id"],
                    session_id=payload["session_id"],
                    event_type=payload["event_type"],
                    severity=payload["severity"],
                    payload_json=payload["payload"],
                    trace_json=payload["trace"],
                )
            )
            db.commit()
        for q in list(self._subscribers):
            q.put_nowait(payload)
        return payload

    def query(self, project_id: str | None = None, run_id: str | None = None, cursor: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        with self._session_factory() as db:
            stmt = select(UnifiedEventRecord).order_by(UnifiedEventRecord.timestamp.asc()).limit(max(1, min(limit, 1000)))
            if project_id:
                stmt = stmt.where(UnifiedEventRecord.project_id == project_id)
            if run_id:
                stmt = stmt.where(UnifiedEventRecord.run_id == run_id)
            if cursor:
                stmt = stmt.where(UnifiedEventRecord.timestamp > cursor)
            rows = db.execute(stmt).scalars().all()
        return [
            {
                "event_id": row.id,
                "timestamp": row.timestamp,
                "source": row.source,
                "project_id": row.project_id,
                "run_id": row.run_id,
                "task_id": row.task_id,
                "agent_id": row.agent_id,
                "session_id": row.session_id,
                "event_type": row.event_type,
                "severity": row.severity,
                "payload": row.payload_json or {},
                "trace": row.trace_json or {},
            }
            for row in rows
        ]

    async def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.add(q)
        try:
            while True:
                yield await q.get()
        finally:
            self._subscribers.discard(q)
