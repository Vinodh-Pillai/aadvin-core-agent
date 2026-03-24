"""Model orchestration layer that routes through provider abstraction."""

from __future__ import annotations

from typing import Any

from aadvin_core_agent.llm import get_provider_client


class ModelOrchestrator:
    """Routes execution requests to a selected provider/model."""

    def __init__(self) -> None:
        self._active_models: set[str] = set()

    def choose_model(self, task_type: str, config: Any) -> str:
        _ = task_type
        return config.model_name

    async def route_request(self, messages: list[dict[str, str]], config: Any, task_type: str = "general") -> dict[str, Any]:
        chosen_model = self.choose_model(task_type, config)
        self.start_model(chosen_model)
        provider_type = config.provider_type.value if hasattr(config.provider_type, "value") else config.provider_type
        provider = get_provider_client(str(provider_type))
        return await provider.generate_response(messages, config)

    def start_model(self, model_name: str) -> None:
        self._active_models.add(model_name)

    def stop_model(self, model_name: str) -> None:
        self._active_models.discard(model_name)

    def monitor_memory_usage(self) -> dict[str, Any]:
        return {
            "active_model_count": len(self._active_models),
            "active_models": sorted(self._active_models),
            "status": "placeholder",
        }
