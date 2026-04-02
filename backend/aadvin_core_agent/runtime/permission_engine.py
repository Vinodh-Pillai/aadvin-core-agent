"""Posture-based permission policy engine for low-HITL autonomy."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aadvin_core_agent.domain.models import PermissionDecision

SYSTEM_PATTERNS = ("sudo ", "apt ", "yum ", "brew ", "systemctl ", "/etc/")
EXTERNAL_PATTERNS = ("curl ", "wget ", "scp ", "ssh ")
PROJECT_WIDE_PATTERNS = ("rm -rf", "git clean", "find . -delete")


@dataclass(slots=True)
class PermissionResult:
    decision: PermissionDecision
    reason: str
    request_type: str | None = None
    options: dict[str, Any] | None = None
    blast_radius_tier: int = 0


class PermissionEngine:
    def __init__(self, posture: str = "autonomous", workspace_root: str | None = None, delete_threshold: int = 20) -> None:
        self.posture = posture
        self.workspace_root = str(Path(workspace_root or ".").resolve())
        self.delete_threshold = delete_threshold

    def _tier_for_command(self, command: str) -> int:
        normalized = command.strip().lower()
        if any(p in normalized for p in SYSTEM_PATTERNS):
            return 3
        if any(p in normalized for p in EXTERNAL_PATTERNS):
            return 4
        if any(p in normalized for p in PROJECT_WIDE_PATTERNS):
            return 2
        if any(k in normalized for k in ("rm ", "mv ", "cp ", "sed -i", "echo ", "cat >")):
            return 1
        return 0

    def _decision_for_tier(self, tier: int) -> PermissionResult:
        if tier == 0:
            return PermissionResult(PermissionDecision.ALLOW, "Tier-0 read operation", blast_radius_tier=tier)

        if self.posture == "autonomous":
            if tier <= 1:
                return PermissionResult(PermissionDecision.ALLOW, "Autonomous posture allows workspace-local mutation", blast_radius_tier=tier)
            if tier == 2:
                return PermissionResult(PermissionDecision.REQUIRE_HUMAN, "Project-wide mutation requires threshold approval", "mutation", {"scope": "approve_run"}, tier)
            return PermissionResult(PermissionDecision.REQUIRE_HUMAN, "High blast radius requires approval", "governance", {"scope": "approve_once"}, tier)

        if self.posture == "balanced":
            if tier == 0:
                return PermissionResult(PermissionDecision.ALLOW, "Balanced posture allows read", blast_radius_tier=tier)
            if tier == 1:
                return PermissionResult(PermissionDecision.REQUIRE_HUMAN, "Balanced posture requires approval for write", "mutation", {"scope": "approve_session"}, tier)
            return PermissionResult(PermissionDecision.REQUIRE_HUMAN, "Balanced posture approval required", "governance", {"scope": "approve_once"}, tier)

        # restricted
        if tier == 0:
            return PermissionResult(PermissionDecision.ALLOW, "Restricted posture allows read", blast_radius_tier=tier)
        return PermissionResult(PermissionDecision.DENY, "Restricted posture blocks mutation", "policy_deny", {"scope": "deny"}, tier)

    def evaluate_command(self, command: str) -> PermissionResult:
        tier = self._tier_for_command(command)
        return self._decision_for_tier(tier)

    def evaluate_path(self, path_escaped: bool, mutating: bool) -> PermissionResult:
        if path_escaped:
            return PermissionResult(PermissionDecision.DENY, "Path escapes workspace", request_type="path_escape", blast_radius_tier=3)
        tier = 1 if mutating else 0
        return self._decision_for_tier(tier)

    def evaluate_tool_invocation(self, tool_name: str, payload: dict[str, Any]) -> PermissionResult:
        if tool_name == "execute_shell":
            return self.evaluate_command(str(payload.get("command", "")))
        if tool_name in {"write_file", "edit_file", "create_directory"}:
            return self._decision_for_tier(1)
        return self._decision_for_tier(0)
