from __future__ import annotations

from .base import BaseAgent
from .models import AgentResult, AgentTask


class RecoveryAgent(BaseAgent):
    def run(self, task: AgentTask, context: dict):
        failed_action = task.payload.get("failed_action", {}) if isinstance(task.payload, dict) else {}
        command = str(failed_action.get("payload", {}).get("command", "")).strip()
        corrected_action = None
        if command.startswith("Create "):
            target = command.split(maxsplit=1)[1] if len(command.split(maxsplit=1)) == 2 else "artifact.txt"
            corrected_action = {"type": "run_command", "payload": {"command": f"touch {target.replace(' ', '_')}"}}
        elif command.lower().startswith("build "):
            corrected_action = {"type": "run_command", "payload": {"command": command.split(maxsplit=1)[1]}}
        elif command.lower().startswith("make ") and "mkdir" not in command.lower():
            target = command.split(maxsplit=1)[1] if len(command.split(maxsplit=1)) == 2 else "new_dir"
            corrected_action = {"type": "run_command", "payload": {"command": f"mkdir -p {target.replace(' ', '-') }"}}
        output = {
            "corrected_action": corrected_action,
            "alternate_actions": [corrected_action] if corrected_action else [],
            "requires_human_input": corrected_action is None,
            "task": {"corrected_action": corrected_action},
            "context_keys": sorted(context.keys()),
        }
        status = "ok" if corrected_action else "needs_human"
        return AgentResult(status=status, output=output, summary=f"recovery analyzed {task.task_id}")
