"""Phase 7: repeated command normalization and detection."""

from __future__ import annotations


def normalize_command(command: str) -> str:
    command = " ".join(command.strip().split())
    command = command.replace("python -m pip", "pip")
    return command.lower()


class RepeatedCommandDetector:
    def __init__(self) -> None:
        self._history: set[str] = set()

    def is_repeated(self, command: str) -> bool:
        norm = normalize_command(command)
        if norm in self._history:
            return True
        self._history.add(norm)
        return False
