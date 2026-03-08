"""Phase 6: strict JSON contract validator and regeneration helper."""

from __future__ import annotations

import json
from pydantic import ValidationError

from aadvin_core_agent.contracts.llm_contract import LLMExecutionResponse


class ContractViolationError(ValueError):
    pass


def validate_contract_json(raw_content: str) -> LLMExecutionResponse:
    try:
        payload = json.loads(raw_content)
    except json.JSONDecodeError as exc:
        raise ContractViolationError(f"Invalid JSON: {exc}") from exc
    try:
        return LLMExecutionResponse.model_validate(payload)
    except ValidationError as exc:
        raise ContractViolationError(f"Contract validation failed: {exc}") from exc


def regeneration_prompt(reason: str) -> str:
    return (
        "Your last response violated the execution JSON contract. "
        f"Reason: {reason}. "
        "Return ONLY valid JSON with required fields and no extra text."
    )
