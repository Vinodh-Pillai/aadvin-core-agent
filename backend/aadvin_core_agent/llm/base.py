"""LLM provider abstraction layer for AadVin Core Agent."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class LLMRequestConfig:
    """Portable request config used by provider clients.

    This mirrors core config fields while allowing direct use in tests
    without requiring pydantic at runtime.
    """

    provider_type: str
    endpoint_url: str
    model_name: str
    api_key: str | None = None
    timeout: int = 60
    retry_count: int = 2


class LLMProviderError(RuntimeError):
    """Raised when an upstream provider call fails."""


class LLMProviderClient(ABC):
    """Common provider interface required by executor runtime."""

    @abstractmethod
    async def generate_response(self, messages: list[dict[str, str]], config: Any) -> dict[str, Any]:
        """Generate a completion response using provider-specific API."""
