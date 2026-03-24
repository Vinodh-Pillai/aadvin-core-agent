"""Helpers for strict JSON extraction from noisy LLM output."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)


@dataclass(slots=True)
class ExtractedJSON:
    parsed: dict[str, Any]
    raw: str


class JSONExtractionError(ValueError):
    """Raised when no valid JSON object can be extracted."""


def strip_think_blocks(text: str) -> str:
    return THINK_BLOCK_RE.sub("", text)


def _extract_balanced_json_candidates(text: str) -> list[str]:
    """Return object candidates, preserving order of appearance."""
    candidates: list[str] = []
    depth = 0
    start: int | None = None
    in_string = False
    escaped = False
    for idx, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
                continue
            if char == "\\":
                escaped = True
                continue
            if char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
            continue

        if char == "{":
            if depth == 0:
                start = idx
            depth += 1
        elif char == "}":
            if depth == 0:
                continue
            depth -= 1
            if depth == 0 and start is not None:
                candidates.append(text[start : idx + 1])
                start = None
    return candidates


def extract_last_json_object(raw_text: str) -> ExtractedJSON:
    cleaned = strip_think_blocks(raw_text)
    candidates = _extract_balanced_json_candidates(cleaned)
    for candidate in reversed(candidates):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return ExtractedJSON(parsed=parsed, raw=raw_text)
    raise JSONExtractionError("No valid JSON object found in model output")
