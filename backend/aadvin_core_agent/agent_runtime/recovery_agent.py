from __future__ import annotations

from .base import LLMBackedAgent


class RecoveryAgent(LLMBackedAgent):
    def __init__(self, **kwargs):
        super().__init__(output_schema={"required": ["failure_classification", "dag_patch"]}, **kwargs)
