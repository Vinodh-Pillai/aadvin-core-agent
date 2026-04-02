from __future__ import annotations

from .base import LLMBackedAgent


class ReviewAgent(LLMBackedAgent):
    def __init__(self, **kwargs):
        super().__init__(output_schema={"required": ["review_artifacts", "remediations"]}, **kwargs)
