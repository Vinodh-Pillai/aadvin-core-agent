"""Runtime policies for architecture mode and delegation guardrails."""

from __future__ import annotations

from dataclasses import dataclass


ARCHITECTURE_MODE_TOOLS = {
    "read_file",
    "grep_files",
    "glob_files",
    "list_tree",
    "stat_path",
    "execute_shell",
}


@dataclass(slots=True)
class DelegationRequest:
    parent_task_id: str
    title: str
    description: str
    depth: int


class ArchitectureModePolicy:
    def allowed_tools(self) -> set[str]:
        return set(ARCHITECTURE_MODE_TOOLS)

    def validate_tool(self, tool_name: str) -> bool:
        return tool_name in ARCHITECTURE_MODE_TOOLS


class DelegationTool:
    def __init__(self, max_depth: int = 3) -> None:
        self.max_depth = max_depth

    def create_child_task_payload(self, request: DelegationRequest) -> dict[str, str]:
        if request.depth >= self.max_depth:
            raise ValueError("Delegation depth exceeded")
        return {
            "parent_task_id": request.parent_task_id,
            "title": request.title,
            "description": request.description,
            "lineage": f"{request.parent_task_id}:{request.depth + 1}",
        }
