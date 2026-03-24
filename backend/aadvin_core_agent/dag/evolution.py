"""Controlled DAG evolution operations with version tracking."""

from __future__ import annotations

from dataclasses import dataclass

from aadvin_core_agent.dag.models import TaskDAG, TaskNode


ALLOWED_OPERATIONS = {"modify_node", "insert_node", "remove_node", "reorder_dependency"}


@dataclass(slots=True)
class EvolutionResult:
    dag: TaskDAG
    changed: bool
    reason: str


def evolve_dag(dag: TaskDAG, operation: str, target_node_id: str, patch: dict, reason: str) -> EvolutionResult:
    if operation not in ALLOWED_OPERATIONS:
        raise ValueError(f"Unsupported DAG evolution operation: {operation}")

    tasks = list(dag.tasks)
    changed = False

    if operation == "modify_node":
        for idx, node in enumerate(tasks):
            if node.task_id == target_node_id:
                data = node.model_dump()
                data.update(patch)
                tasks[idx] = TaskNode.model_validate(data)
                changed = True
                break
    elif operation == "insert_node":
        new_node = TaskNode.model_validate(patch)
        tasks.append(new_node)
        changed = True
    elif operation == "remove_node":
        original = len(tasks)
        tasks = [node for node in tasks if node.task_id != target_node_id]
        changed = len(tasks) != original
        for node in tasks:
            node.depends_on = [dep for dep in node.depends_on if dep != target_node_id]
            node.children = [child for child in node.children if child != target_node_id]
    elif operation == "reorder_dependency":
        src = patch.get("from")
        dst = patch.get("to")
        for node in tasks:
            if node.task_id == target_node_id:
                deps = [dep for dep in node.depends_on if dep != src]
                if dst and dst not in deps:
                    deps.append(dst)
                node.depends_on = deps
                changed = True
                break

    return EvolutionResult(dag=TaskDAG(goal_id=dag.goal_id, tasks=tasks), changed=changed, reason=reason)
