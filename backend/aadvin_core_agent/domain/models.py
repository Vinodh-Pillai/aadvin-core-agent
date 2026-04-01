"""Phase 1/2 domain contracts for runtime and orchestration kernel."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


class TaskState(str, Enum):
    DRAFT = "draft"
    QUEUED = "queued"
    READY = "ready"
    ASSIGNED = "assigned"
    RUNNING = "running"
    WAITING_TOOL = "waiting_tool"
    WAITING_APPROVAL = "waiting_approval"
    BLOCKED = "blocked"
    RETRYING = "retrying"
    VALIDATING = "validating"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INVALIDATED = "invalidated"


class GoalRunState(str, Enum):
    CREATED = "created"
    PLANNING = "planning"
    EXECUTING = "executing"
    WAITING_APPROVAL = "waiting_approval"
    VALIDATING = "validating"
    REPLANNING = "replanning"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SessionState(str, Enum):
    CREATED = "created"
    ACTIVE = "active"
    PAUSED = "paused"
    AWAITING_PERMISSION = "awaiting_permission"
    INTERRUPTED = "interrupted"
    RESUMED = "resumed"
    CLOSED = "closed"
    FAILED = "failed"


class PermissionDecision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    REQUIRE_HUMAN = "require_human"


@dataclass(slots=True)
class CommandInvocation:
    id: str
    session_id: str
    task_id: str | None
    command_text: str
    normalized_command: str
    started_at: str = field(default_factory=utc_now)
    ended_at: str | None = None
    exit_code: int | None = None
    status: str = "created"
    timeout_ms: int = 120_000
    evidence_linkage: dict[str, Any] = field(default_factory=dict)
    approval_required: bool = False
    approval_request_id: str | None = None
