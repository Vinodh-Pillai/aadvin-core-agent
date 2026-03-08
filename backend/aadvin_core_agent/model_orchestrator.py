"""Future model orchestration layer placeholder."""


class ModelOrchestrator:
    """Routes requests to models/providers (Phase 0 skeleton)."""

    def choose_model(self, task_type: str) -> str:
        return "default"

    def route_request(self) -> None:
        return None

    def start_model(self) -> None:
        return None

    def stop_model(self) -> None:
        return None

    def monitor_memory_usage(self) -> dict:
        return {"status": "not_implemented"}
