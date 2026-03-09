"""Provider factory and registry helpers."""

from __future__ import annotations

from .base import LLMProviderClient
from .providers import OllamaProvider, OpenAICompatibleProvider


_PROVIDER_MAP: dict[str, type[LLMProviderClient]] = {
    "ollama": OllamaProvider,
    "openai_compatible": OpenAICompatibleProvider,
    "vllm": OpenAICompatibleProvider,
    "lm_studio": OpenAICompatibleProvider,
}


def get_provider_client(provider_type: str) -> LLMProviderClient:
    """Return provider client instance for a configured provider type."""
    normalized = provider_type.strip().lower().replace("-", "_")
    if normalized not in _PROVIDER_MAP:
        supported = ", ".join(sorted(_PROVIDER_MAP))
        raise ValueError(f"Unsupported provider_type='{provider_type}'. Supported: {supported}")
    return _PROVIDER_MAP[normalized]()
