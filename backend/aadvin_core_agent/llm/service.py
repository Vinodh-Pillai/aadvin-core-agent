"""Enterprise LLM service wrapper with extraction and health probing."""

from __future__ import annotations

import json
import logging
from typing import Any

from aadvin_core_agent.llm import get_provider_client
from aadvin_core_agent.llm.json_extract import JSONExtractionError, extract_last_json_object

logger = logging.getLogger(__name__)


class LLMService:
    def __init__(self) -> None:
        self._last_error: str | None = None

    async def run_json(self, *, messages: list[dict[str, str]], config: Any, task_type: str) -> dict[str, Any]:
        provider = get_provider_client(str(config.provider_type.value if hasattr(config.provider_type, "value") else config.provider_type))
        logger.info("llm.request", extra={"task_type": task_type, "provider": str(config.provider_type), "model": config.model_name})
        response = await provider.generate_response(messages, config)
        content = str(response.get("content", ""))
        try:
            extracted = extract_last_json_object(content)
            parsed = extracted.parsed
            self._last_error = None
            logger.info("llm.response.parsed", extra={"task_type": task_type, "keys": sorted(parsed.keys())})
            return {"parsed": parsed, "raw": extracted.raw, "provider_raw": response.get("raw", {})}
        except JSONExtractionError as exc:
            self._last_error = str(exc)
            logger.warning("llm.response.unparseable", extra={"task_type": task_type, "error": str(exc)})
            return {"parsed": None, "raw": content, "provider_raw": response.get("raw", {}), "error": str(exc)}

    async def health(self, config: Any) -> dict[str, Any]:
        probe_messages = [{"role": "system", "content": "Return JSON only: {\"ok\":true}"}, {"role": "user", "content": "health-check"}]
        result = await self.run_json(messages=probe_messages, config=config, task_type="health")
        healthy = bool(result.get("parsed") and result["parsed"].get("ok") in {True, "true", "True", 1})
        return {"status": "ok" if healthy else "degraded", "last_error": self._last_error, "raw": result.get("raw", "")[:1000]}
