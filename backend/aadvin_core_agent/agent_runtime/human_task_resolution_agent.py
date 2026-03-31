from __future__ import annotations

from .base import BaseAgent
from .models import AgentResult, AgentTask


class HumanTaskResolutionAgent(BaseAgent):
    def run(self, task: AgentTask, context: dict):
        payload = {"task": task.payload, "context_keys": sorted(context.keys())}
        return AgentResult(status="ok", output=payload, summary=f"{self.id} completed task {task.task_id}")
