"""Prompt contracts for planner/executor/validator/replanner/evolution roles."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class MachineContext:
    os: str
    shell: str
    workspace: str
    tools: dict[str, Any]

    def as_json(self) -> str:
        return json.dumps(
            {
                "os": self.os,
                "shell": self.shell,
                "workspace": self.workspace,
                "tools": self.tools,
            },
            sort_keys=True,
        )


PROMPT_SCHEMAS: dict[str, dict[str, Any]] = {
    "dag_planner": {
        "goal_id": "string",
        "title": "string",
        "nodes": [{"node_id": "string", "title": "string", "depends_on": ["string"], "executor": "run_command|write_file|read_file|scaffold_project|run_tests", "validator": "file_exists|command_success|api_response|build_success", "input": {}}],
    },
    "node_executor": {"actions": [{"type": "run_command|write_file|read_file|scaffold_project|run_tests", "payload": {}}]},
    "validator": {"status": "success|fail", "retryable": True, "reason": "string", "next_action_hint": "string"},
    "replanner": {"operation": "modify_node|insert_node|remove_node|reorder_dependency", "target_node_id": "string", "patch": {}},
    "dag_evolution": {"reason": "string", "operations": [{"operation": "modify_node|insert_node|remove_node|reorder_dependency", "target_node_id": "string", "patch": {}}]},
}


ROLE_INSTRUCTION = {
    "dag_planner": "You are DAG Planner. Return STRICT JSON only.",
    "node_executor": (
        "You are an execution agent.\n\n"
        "CRITICAL:\n"
        "- ONLY return executable commands\n"
        "- NO natural language\n"
        "- NO descriptions\n"
        "- Commands must run directly in shell\n\n"
        "INVALID:\n"
        "'Create a stickman animation...'\n\n"
        "VALID:\n"
        "mkdir stickman-app\n"
        "cd stickman-app\n"
        "pip install opencv-python mediapipe\n"
        "python main.py\n\n"
        "Environment:\n"
        "- OS: Windows\n"
        "- Shell: PowerShell\n\n"
        "Return STRICT JSON:\n"
        "{\n"
        '  "action": "run_command",\n'
        '  "command": "..."\n'
        "}"
    ),
    "validator": "You are Validator. Return STRICT JSON only.",
    "replanner": "You are Replanner for failed nodes. Return STRICT JSON only.",
    "dag_evolution": "You are DAG Evolution controller. Return STRICT JSON only.",
}


def build_system_prompt(role: str, machine_context: MachineContext) -> str:
    schema = PROMPT_SCHEMAS[role]
    return (
        f"{ROLE_INSTRUCTION[role]} "
        "Do not include markdown or prose. "
        f"Machine context: {machine_context.as_json()}. "
        f"Output contract schema: {json.dumps(schema, sort_keys=True)}"
    )
