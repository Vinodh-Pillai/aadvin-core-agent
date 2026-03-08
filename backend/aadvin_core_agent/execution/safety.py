"""Phase 5: Command safety guardrails."""

from __future__ import annotations

DANGEROUS_PATTERNS = [
    "rm -rf /",
    "shutdown",
    "reboot",
    "mkfs",
    "dd ",
    "chmod -R 777 /",
]


def is_command_allowed(command: str) -> tuple[bool, str | None]:
    normalized = command.lower().strip()
    for pattern in DANGEROUS_PATTERNS:
        if pattern in normalized:
            return False, pattern
    return True, None
