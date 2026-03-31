from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import AgentResult, AgentTask


@dataclass(slots=True)
class BaseAgent:
    id: str
    name: str
    role: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    allowed_tools: list[str] = field(default_factory=list)
    local_memory_scope: str = "goal"

    def run(self, task: AgentTask, context: dict[str, Any]) -> AgentResult:
        return AgentResult(status="ok", output={"task": task.payload, "context": context}, summary=f"{self.name} executed")
