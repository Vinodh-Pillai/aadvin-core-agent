"""Unified event envelope contract shared by runtime, orchestration, and UI streams."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import uuid
from typing import Any


def utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


@dataclass(slots=True)
class EventEnvelope:
    source: str
    event_type: str
    payload: dict[str, Any]
    severity: str = "info"
    project_id: str | None = None
    run_id: str | None = None
    task_id: str | None = None
    agent_id: str | None = None
    session_id: str | None = None
    trace: dict[str, Any] = field(default_factory=dict)
    event_id: str = field(default_factory=lambda: f"evt-{uuid.uuid4().hex[:12]}")
    timestamp: str = field(default_factory=utc_now)

    def as_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "source": self.source,
            "project_id": self.project_id,
            "run_id": self.run_id,
            "task_id": self.task_id,
            "agent_id": self.agent_id,
            "session_id": self.session_id,
            "event_type": self.event_type,
            "severity": self.severity,
            "payload": self.payload,
            "trace": self.trace,
        }
