"""Centralized permission engine for tool/command/path decisions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aadvin_core_agent.domain.models import PermissionDecision


DANGEROUS_PATTERNS = (
    "rm -rf",
    "chmod -R",
    "chown -R",
    "git reset --hard",
    "git clean -fd",
    "apt install",
    "yum install",
    "killall",
    "pkill -f",
)


@dataclass(slots=True)
class PermissionResult:
    decision: PermissionDecision
    reason: str
    request_type: str | None = None
    options: dict[str, Any] | None = None


class PermissionEngine:
    def evaluate_command(self, command: str) -> PermissionResult:
        normalized = command.strip().lower()
        for pattern in DANGEROUS_PATTERNS:
            if pattern in normalized:
                return PermissionResult(
                    decision=PermissionDecision.REQUIRE_HUMAN,
                    reason=f"Command matches dangerous pattern: {pattern}",
                    request_type="command_execution",
                    options={"scope": "one-time", "pattern": pattern},
                )
        return PermissionResult(decision=PermissionDecision.ALLOW, reason="Command allowed")

    def evaluate_path(self, path_escaped: bool, mutating: bool) -> PermissionResult:
        if path_escaped:
            return PermissionResult(PermissionDecision.DENY, "Path escapes workspace", request_type="path_escape")
        if mutating:
            return PermissionResult(
                PermissionDecision.REQUIRE_HUMAN,
                "Path mutation needs approval",
                request_type="path_write",
                options={"scope": "session"},
            )
        return PermissionResult(PermissionDecision.ALLOW, "Path access allowed")

    def evaluate_tool_invocation(self, tool_name: str, payload: dict[str, Any]) -> PermissionResult:
        if tool_name == "execute_shell":
            return self.evaluate_command(str(payload.get("command", "")))
        return PermissionResult(PermissionDecision.ALLOW, f"Tool {tool_name} allowed")
