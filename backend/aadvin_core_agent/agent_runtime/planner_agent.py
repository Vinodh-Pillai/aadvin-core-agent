from __future__ import annotations

from .base import LLMBackedAgent


class PlannerAgent(LLMBackedAgent):
    def __init__(self, **kwargs):
        super().__init__(
            output_schema={"required": ["dag_patch", "research_tasks"]},
            **kwargs,
        )
