"""Strict response schema for executor-facing LLM output."""

from pydantic import BaseModel, ConfigDict, Field

from aadvin_core_agent.core.enums import CommandSafety, GoalStatus, StateClassification, TaskStatus


class LLMExecutionResponse(BaseModel):
    """Strict JSON-only contract for agent execution steps."""

    model_config = ConfigDict(extra="forbid")

    state_classification: StateClassification
    current_task_id: str = Field(min_length=1)
    command: str = Field(min_length=1)
    command_safety: CommandSafety
    task_status: TaskStatus
    goal_status: GoalStatus
