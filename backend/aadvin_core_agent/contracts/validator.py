"""Phase 6: strict JSON contract validator and regeneration helper."""

from __future__ import annotations

import importlib
import json
from dataclasses import dataclass
from typing import Any

from aadvin_core_agent.core.enums import CommandSafety, GoalStatus, StateClassification, TaskStatus


class ContractViolationError(ValueError):
    pass


@dataclass(slots=True)
class FallbackContract:
    state_classification: str
    current_task_id: str
    command: str
    command_safety: str
    task_status: str
    goal_status: str

    def model_dump(self) -> dict[str, Any]:
        return {
            "state_classification": self.state_classification,
            "current_task_id": self.current_task_id,
            "command": self.command,
            "command_safety": self.command_safety,
            "task_status": self.task_status,
            "goal_status": self.goal_status,
        }


def _validate_fallback(payload: dict[str, Any]) -> FallbackContract:
    required = [
        "state_classification",
        "current_task_id",
        "command",
        "command_safety",
        "task_status",
        "goal_status",
    ]
    missing = [field for field in required if field not in payload]
    if missing:
        raise ContractViolationError(f"Missing required field(s): {', '.join(missing)}")

    extra = set(payload) - set(required)
    if extra:
        raise ContractViolationError(f"Unexpected field(s): {', '.join(sorted(extra))}")

    if payload["state_classification"] not in {e.value for e in StateClassification}:
        raise ContractViolationError("Invalid state_classification")
    if payload["command_safety"] not in {e.value for e in CommandSafety}:
        raise ContractViolationError("Invalid command_safety")
    if payload["task_status"] not in {e.value for e in TaskStatus}:
        raise ContractViolationError("Invalid task_status")
    if payload["goal_status"] not in {e.value for e in GoalStatus}:
        raise ContractViolationError("Invalid goal_status")

    if not str(payload["current_task_id"]).strip() or not str(payload["command"]).strip():
        raise ContractViolationError("current_task_id and command must be non-empty")

    return FallbackContract(**{k: str(v) for k, v in payload.items()})


def validate_contract_json(raw_content: str):
    try:
        payload = json.loads(raw_content)
    except json.JSONDecodeError as exc:
        raise ContractViolationError(f"Invalid JSON: {exc}") from exc

    try:
        llm_contract = importlib.import_module("aadvin_core_agent.contracts.llm_contract")
        response_type = getattr(llm_contract, "LLMExecutionResponse")
        return response_type.model_validate(payload)
    except Exception:
        return _validate_fallback(payload)


def regeneration_prompt(reason: str) -> str:
    return (
        "Your last response violated the execution JSON contract. "
        f"Reason: {reason}. "
        "Return ONLY valid JSON with required fields and no extra text."
    )
