from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


@dataclass(slots=True)
class AgentTask:
    task_id: str
    goal_id: str
    node_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AgentResult:
    status: str
    output: dict[str, Any]
    summary: str


@dataclass(slots=True)
class WorkspaceState:
    goal_id: str
    current_working_directory: str
    known_directories: list[str] = field(default_factory=list)
    known_files: list[str] = field(default_factory=list)
    modified_files: list[str] = field(default_factory=list)
    created_files: list[str] = field(default_factory=list)
    deleted_files: list[str] = field(default_factory=list)
    installed_dependencies: list[str] = field(default_factory=list)
    package_managers_used: list[str] = field(default_factory=list)
    successful_commands: list[str] = field(default_factory=list)
    failed_commands: list[str] = field(default_factory=list)
    last_validation_result: dict[str, Any] = field(default_factory=dict)
    last_checkpoint_id: str | None = None
    unresolved_issues: list[str] = field(default_factory=list)
    node_outputs: dict[str, list[str]] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)
    environment_notes: list[str] = field(default_factory=list)
    retry_constraints: list[str] = field(default_factory=list)
    updated_at: str = field(default_factory=utc_now)

    def record_command(self, command: str, ok: bool) -> None:
        if ok:
            if command not in self.successful_commands:
                self.successful_commands.append(command)
        else:
            self.failed_commands.append(command)
        self.updated_at = utc_now()

    def world_state_summary(self, *, next_objective: str, why_failed: str = "") -> str:
        succeeded = ", ".join(self.successful_commands[-5:]) or "none"
        failed = self.failed_commands[-1] if self.failed_commands else "none"
        existing = ", ".join((self.known_directories + self.known_files)[:12]) or "none"
        no_repeat = "; ".join(self.retry_constraints[-5:]) or "avoid repeating failed or completed actions"
        reason = why_failed or (self.last_validation_result.get("reason") if isinstance(self.last_validation_result, dict) else "") or "n/a"
        return (
            "Workspace execution summary:\n"
            f"- what already succeeded: {succeeded}\n"
            f"- what currently exists in workspace: {existing}\n"
            f"- what failed most recently: {failed}\n"
            f"- why it failed: {reason}\n"
            f"- what should not be repeated: {no_repeat}\n"
            f"- the exact next objective: {next_objective}"
        )


@dataclass(slots=True)
class GoalTimelineEvent:
    timestamp: str
    goal_id: str
    node_id: str | None
    source_type: str
    source_id: str
    event_type: str
    summary: str
    payload: dict[str, Any] = field(default_factory=dict)
    related_artifacts: list[str] = field(default_factory=list)
    checkpoint_id: str | None = None
    attempt_id: str | None = None
