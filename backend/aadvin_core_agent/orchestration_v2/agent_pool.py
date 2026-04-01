"""Agent pool and score-based scheduler primitives."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class AgentDefinition:
    id: str
    role: str
    capabilities: set[str]
    domain_specialization: set[str] = field(default_factory=set)
    max_concurrency: int = 1
    current_load: int = 0
    historical_success: float = 0.5
    cost_penalty: float = 0.0
    weak_model: bool = False


@dataclass(slots=True)
class TaskEnvelope:
    id: str
    task_type: str
    required_capabilities: set[str]
    complexity_score: float = 0.5
    uncertainty_score: float = 0.5
    domain_tags: set[str] = field(default_factory=set)


@dataclass(slots=True)
class SchedulingDecision:
    agent_id: str
    score: float
    rationale: str


class AgentPool:
    def __init__(self) -> None:
        self._agents: dict[str, AgentDefinition] = {}

    def register(self, agent: AgentDefinition) -> None:
        self._agents[agent.id] = agent

    def list_available(self) -> list[AgentDefinition]:
        return [a for a in self._agents.values() if a.current_load < a.max_concurrency]


class ScoreScheduler:
    def select(self, task: TaskEnvelope, agents: list[AgentDefinition]) -> SchedulingDecision:
        best: SchedulingDecision | None = None
        for agent in agents:
            capability = len(task.required_capabilities & agent.capabilities) / max(1, len(task.required_capabilities))
            domain = len(task.domain_tags & agent.domain_specialization) / max(1, len(task.domain_tags) or 1)
            availability = 1.0 - (agent.current_load / max(1, agent.max_concurrency))
            overload_penalty = 0.5 if agent.current_load >= agent.max_concurrency else 0.0
            uncertainty_penalty = 0.3 if task.uncertainty_score > 0.7 and agent.weak_model else 0.0
            score = capability + domain + availability + agent.historical_success - agent.cost_penalty - overload_penalty - uncertainty_penalty
            rationale = f"capability={capability:.2f}, domain={domain:.2f}, availability={availability:.2f}, success={agent.historical_success:.2f}"
            if best is None or score > best.score:
                best = SchedulingDecision(agent_id=agent.id, score=score, rationale=rationale)
        if best is None:
            raise ValueError("No candidate agents available")
        return best
