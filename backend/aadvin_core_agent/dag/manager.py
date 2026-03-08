"""Phase 4: DAG execution readiness manager."""

from __future__ import annotations

from aadvin_core_agent.core.enums import TaskStatus
from aadvin_core_agent.dag.models import TaskDAG, TaskNode


class TaskDAGManager:
    def __init__(self, dag: TaskDAG):
        self.dag = dag

    def get_task(self, task_id: str) -> TaskNode:
        for task in self.dag.tasks:
            if task.task_id == task_id:
                return task
        raise KeyError(task_id)

    def ready_tasks(self) -> list[TaskNode]:
        done = {t.task_id for t in self.dag.tasks if t.status == TaskStatus.COMPLETED}
        ready: list[TaskNode] = []
        for task in self.dag.tasks:
            if task.status not in {TaskStatus.PENDING, TaskStatus.READY}:
                continue
            if set(task.depends_on).issubset(done):
                task.status = TaskStatus.READY
                ready.append(task)
        return sorted(ready, key=lambda t: t.priority)

    def mark_status(self, task_id: str, status: TaskStatus) -> TaskNode:
        task = self.get_task(task_id)
        task.status = status
        return task
