"""Contracts for agent invocation, ARA access, consensus, and DAG evolution."""

from __future__ import annotations

from typing import Any, Literal, TypedDict


class AgentInvocation(TypedDict):
    invocation_id: str
    source_agent_id: str
    target_agent_id: str
    goal_id: str
    node_id: str
    required_artifacts: list[dict[str, str]]
    payload: dict[str, Any]


class ArtifactReadRequest(TypedDict):
    requester_agent_id: str
    artifact_id: str
    requested_version: str | None
    reason: str


class ArtifactWriteRequest(TypedDict):
    requester_agent_id: str
    artifact_id: str
    based_on_version: str | None
    goal_id: str
    content: dict[str, Any]
    traceability_refs: list[str]


class ConflictReport(TypedDict):
    conflict_id: str
    conflict_type: str
    parties: list[str]
    positions: list[dict[str, Any]]
    blocking_artifact: dict[str, Any]
    context: dict[str, Any]
    attempt_count: int


class ConsensusDecision(TypedDict):
    conflict_id: str
    strategy_used: Literal["EVIDENCE_BASED", "SYNTHESIS", "NEGOTIATED", "ESCALATED"]
    rationale: str
    resolution_actions: list[dict[str, Any]]
    escalated_to_human: bool


class HumanTaskCreation(TypedDict):
    task_type: str
    reason: str
    related_goal_id: str
    related_node_id: str
    structured_brief: dict[str, Any]


class NodeExecutionAttempt(TypedDict):
    goal_id: str
    node_id: str
    attempt: int
    planner_action: dict[str, Any]
    executor_result: dict[str, Any]
    validator_result: dict[str, Any]


class DAGEvolutionRecord(TypedDict):
    goal_id: str
    previous_version: int
    new_version: int
    changed_by_agent_id: str
    reason: str
    inserted_nodes: list[str]
    removed_nodes: list[str]
    changed_nodes: list[str]
