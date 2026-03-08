"""Phase 8: context token tracking and compaction triggers."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class ContextSnapshot:
    goal: str
    dag_state: str
    completed_tasks: list[str]
    remaining_tasks: list[str]
    command_history: list[str]
    dependency_installs: list[str]
    failure_patterns: list[str]
    approvals: list[str]


@dataclass
class ContextManager:
    token_limit: int = 8000
    compaction_threshold: float = 0.5
    current_tokens: int = 0
    session_number: int = 1
    summaries: list[str] = field(default_factory=list)

    def add_tokens(self, count: int) -> bool:
        self.current_tokens += max(0, count)
        return self.current_tokens >= int(self.token_limit * self.compaction_threshold)

    def compact(self, snapshot: ContextSnapshot) -> str:
        summary = (
            f"Goal: {snapshot.goal}\n"
            f"DAG: {snapshot.dag_state}\n"
            f"Completed: {', '.join(snapshot.completed_tasks)}\n"
            f"Remaining: {', '.join(snapshot.remaining_tasks)}\n"
            f"Command history: {' | '.join(snapshot.command_history[-5:])}\n"
            f"Dependency installs: {', '.join(snapshot.dependency_installs)}\n"
            f"Failures: {', '.join(snapshot.failure_patterns)}\n"
            f"Approvals: {', '.join(snapshot.approvals)}"
        )
        self.summaries.append(summary)
        self.current_tokens = 0
        self.session_number += 1
        return summary
