"""Phase 14: local child-agent scaffolding."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class ChildAgent:
    agent_id: str
    role: str
    status: str = "idle"


class ChildAgentManager:
    def __init__(self) -> None:
        self._agents: dict[str, ChildAgent] = {}

    def spawn(self, agent_id: str, role: str) -> ChildAgent:
        agent = ChildAgent(agent_id=agent_id, role=role, status="active")
        self._agents[agent_id] = agent
        return agent

    def list_agents(self) -> list[ChildAgent]:
        return sorted(self._agents.values(), key=lambda a: a.agent_id)
