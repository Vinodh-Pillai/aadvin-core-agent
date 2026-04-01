"""Explicit task/goal/session lifecycle state machines."""

from __future__ import annotations

from aadvin_core_agent.domain.models import GoalRunState, SessionState, TaskState


class InvalidTransitionError(ValueError):
    pass


class TaskLifecycleService:
    _allowed = {
        TaskState.DRAFT: {TaskState.QUEUED},
        TaskState.QUEUED: {TaskState.READY},
        TaskState.READY: {TaskState.ASSIGNED, TaskState.INVALIDATED, TaskState.CANCELLED},
        TaskState.ASSIGNED: {TaskState.RUNNING, TaskState.CANCELLED},
        TaskState.RUNNING: {
            TaskState.WAITING_TOOL,
            TaskState.WAITING_APPROVAL,
            TaskState.VALIDATING,
            TaskState.RETRYING,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.CANCELLED,
        },
        TaskState.WAITING_TOOL: {TaskState.RUNNING, TaskState.CANCELLED},
        TaskState.WAITING_APPROVAL: {TaskState.RUNNING, TaskState.CANCELLED},
        TaskState.RETRYING: {TaskState.READY, TaskState.CANCELLED},
        TaskState.BLOCKED: {TaskState.READY, TaskState.CANCELLED},
        TaskState.VALIDATING: {TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELLED},
        TaskState.COMPLETED: {TaskState.INVALIDATED},
        TaskState.FAILED: {TaskState.INVALIDATED},
        TaskState.CANCELLED: set(),
        TaskState.INVALIDATED: set(),
    }

    def transition(self, current: TaskState, target: TaskState) -> TaskState:
        if target in self._allowed.get(current, set()):
            return target
        raise InvalidTransitionError(f"Invalid task transition: {current.value} -> {target.value}")


class GoalRunLifecycleService:
    _allowed = {
        GoalRunState.CREATED: {GoalRunState.PLANNING, GoalRunState.CANCELLED},
        GoalRunState.PLANNING: {GoalRunState.EXECUTING, GoalRunState.FAILED, GoalRunState.CANCELLED},
        GoalRunState.EXECUTING: {GoalRunState.WAITING_APPROVAL, GoalRunState.VALIDATING, GoalRunState.REPLANNING, GoalRunState.FAILED, GoalRunState.CANCELLED},
        GoalRunState.WAITING_APPROVAL: {GoalRunState.EXECUTING, GoalRunState.CANCELLED},
        GoalRunState.VALIDATING: {GoalRunState.COMPLETED, GoalRunState.FAILED, GoalRunState.REPLANNING},
        GoalRunState.REPLANNING: {GoalRunState.EXECUTING, GoalRunState.FAILED, GoalRunState.CANCELLED},
        GoalRunState.COMPLETED: set(),
        GoalRunState.FAILED: set(),
        GoalRunState.CANCELLED: set(),
    }

    def transition(self, current: GoalRunState, target: GoalRunState) -> GoalRunState:
        if target in self._allowed.get(current, set()):
            return target
        raise InvalidTransitionError(f"Invalid run transition: {current.value} -> {target.value}")


class SessionLifecycleService:
    _allowed = {
        SessionState.CREATED: {SessionState.ACTIVE, SessionState.FAILED},
        SessionState.ACTIVE: {SessionState.PAUSED, SessionState.AWAITING_PERMISSION, SessionState.INTERRUPTED, SessionState.CLOSED, SessionState.FAILED},
        SessionState.PAUSED: {SessionState.RESUMED, SessionState.CLOSED},
        SessionState.AWAITING_PERMISSION: {SessionState.ACTIVE, SessionState.FAILED},
        SessionState.INTERRUPTED: {SessionState.RESUMED, SessionState.FAILED},
        SessionState.RESUMED: {SessionState.ACTIVE, SessionState.CLOSED},
        SessionState.CLOSED: set(),
        SessionState.FAILED: set(),
    }

    def transition(self, current: SessionState, target: SessionState) -> SessionState:
        if target in self._allowed.get(current, set()):
            return target
        raise InvalidTransitionError(f"Invalid session transition: {current.value} -> {target.value}")
