from __future__ import annotations

from .base import LLMBackedAgent


class ValidationAgent(LLMBackedAgent):
    def __init__(self, **kwargs):
        super().__init__(output_schema={"required": ["validation_runs", "evidence_map"]}, **kwargs)
