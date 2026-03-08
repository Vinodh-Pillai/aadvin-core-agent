"""Concrete LLM provider clients."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib import error, request

from .base import LLMProviderClient, LLMProviderError


class BaseHTTPProvider(LLMProviderClient):
    """HTTP provider helper with basic retry behavior."""

    async def _post_json(self, *, url: str, payload: dict[str, Any], timeout: int, headers: dict[str, str], retry_count: int) -> dict[str, Any]:
        last_error: Exception | None = None
        body = json.dumps(payload).encode("utf-8")

        for attempt in range(retry_count + 1):
            req = request.Request(url=url, data=body, headers=headers, method="POST")
            try:
                return await asyncio.to_thread(self._execute_request, req, timeout)
            except (error.URLError, error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt >= retry_count:
                    break
                await asyncio.sleep(min(0.25 * (attempt + 1), 1.0))

        raise LLMProviderError(f"Provider request failed after retries: {last_error}")

    @staticmethod
    def _execute_request(req: request.Request, timeout: int) -> dict[str, Any]:
        with request.urlopen(req, timeout=timeout) as resp:  # nosec B310
            data = resp.read().decode("utf-8")
            return json.loads(data)


class OllamaProvider(BaseHTTPProvider):
    """Ollama chat API client."""

    async def generate_response(self, messages: list[dict[str, str]], config: Any) -> dict[str, Any]:
        endpoint = str(config.endpoint_url).rstrip("/") + "/api/chat"
        payload = {
            "model": config.model_name,
            "messages": messages,
            "stream": False,
        }
        response = await self._post_json(
            url=endpoint,
            payload=payload,
            timeout=config.timeout,
            headers={"Content-Type": "application/json"},
            retry_count=config.retry_count,
        )

        content = response.get("message", {}).get("content", "")
        return {"content": content, "raw": response}


class OpenAICompatibleProvider(BaseHTTPProvider):
    """OpenAI-compatible chat completions client (OpenAI/vLLM/LM Studio)."""

    async def generate_response(self, messages: list[dict[str, str]], config: Any) -> dict[str, Any]:
        endpoint = str(config.endpoint_url).rstrip("/") + "/v1/chat/completions"
        headers = {"Content-Type": "application/json"}
        if config.api_key:
            headers["Authorization"] = f"Bearer {config.api_key}"

        payload = {
            "model": config.model_name,
            "messages": messages,
            "temperature": 0,
        }

        response = await self._post_json(
            url=endpoint,
            payload=payload,
            timeout=config.timeout,
            headers=headers,
            retry_count=config.retry_count,
        )

        choices = response.get("choices") or []
        message = choices[0].get("message", {}) if choices else {}
        content = message.get("content", "")
        return {"content": content, "raw": response}
