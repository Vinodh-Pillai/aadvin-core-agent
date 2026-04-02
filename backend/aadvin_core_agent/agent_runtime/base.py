from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from aadvin_core_agent.llm.service import LLMService
from aadvin_core_agent.persistence.factory_models import PersonaRecord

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
        raise NotImplementedError


class LLMBackedAgent(BaseAgent):
    def __init__(self, *, llm_service: LLMService, db_session_factory: Any, llm_config: Any, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.llm_service = llm_service
        self.db_session_factory = db_session_factory
        self.llm_config = llm_config

    def _load_persona(self) -> dict[str, Any]:
        with self.db_session_factory() as db:  # type: Session
            row = db.execute(
                select(PersonaRecord).where(PersonaRecord.name == self.role, PersonaRecord.is_active.is_(True)).order_by(desc(PersonaRecord.version))
            ).scalars().first()
            if row is None:
                return {"role": self.role, "purpose": f"Default persona for {self.role}", "version": 1}
            return {
                "role": row.name,
                "purpose": row.purpose,
                "style": row.behavior_style,
                "constraints": row.operating_constraints_json,
                "version": row.version,
            }

    def _system_prompt(self, persona: dict[str, Any], context: dict[str, Any]) -> str:
        return (
            f"You are {self.name} ({self.role}) persona v{persona.get('version')}\\n"
            f"Purpose: {persona.get('purpose')}\\n"
            f"Constraints: {persona.get('constraints', {})}\\n"
            f"Run context: {context}\\n"
            "Return strict JSON only matching the output schema."
        )

    def run(self, task: AgentTask, context: dict[str, Any]) -> AgentResult:
        persona = self._load_persona()
        messages = [
            {"role": "system", "content": self._system_prompt(persona, context)},
            {"role": "user", "content": str({"task": task.payload, "task_id": task.task_id, "schema": self.output_schema})},
        ]
        response = asyncio.run(self.llm_service.run_json(messages=messages, config=self.llm_config, task_type=self.role))
        parsed = response.get("parsed") or {}
        if self.output_schema:
            required = set(self.output_schema.get("required", []))
            missing = sorted(required - set(parsed.keys()))
            if missing:
                return AgentResult(status="failed", output={"error": "schema_validation_failed", "missing": missing, "raw": response.get("raw", "")}, summary=f"{self.name} response failed schema validation")
        return AgentResult(status="ok", output=parsed, summary=f"{self.name} generated persona-backed plan")
