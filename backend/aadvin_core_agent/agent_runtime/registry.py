from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from .base import BaseAgent
from .models import AgentResult, AgentTask


class AgentRegistry:
    def __init__(self, emitter: Callable[[str, dict[str, Any]], None] | None = None) -> None:
        self._agents: dict[str, BaseAgent] = {}
        self._emitter = emitter

    def register(self, agent: BaseAgent) -> None:
        self._agents[agent.id] = agent

    def list_agents(self) -> list[dict[str, Any]]:
        return [asdict(agent) for agent in self._agents.values()]

    def invoke(self, agent_id: str, task: AgentTask, context: dict[str, Any]) -> AgentResult:
        agent = self._agents.get(agent_id)
        if not agent:
            raise KeyError(f"unknown agent: {agent_id}")
        if self._emitter:
            self._emitter("AGENT_INVOKED", {"agent_id": agent_id, "task_id": task.task_id, "node_id": task.node_id})
        result = agent.run(task, context)
        if self._emitter:
            self._emitter("AGENT_COMPLETED", {"agent_id": agent_id, "task_id": task.task_id, "node_id": task.node_id, "status": result.status, "summary": result.summary})
        return result
