"""Durable workflow engine placeholder for event sourcing."""


class WorkflowEngine:
    """Phase-0 skeleton for event-sourced workflow runtime."""

    def append_event(self, event_type: str, payload: dict) -> None:
        _ = (event_type, payload)

    def replay(self, goal_id: str) -> dict:
        _ = goal_id
        return {"goal_id": goal_id, "state": "not_implemented"}
