"""FastAPI app wiring for runtime APIs and websocket stream."""

from __future__ import annotations

import importlib
from typing import Any

from aadvin_core_agent.orchestration.executor import default_runtime
from aadvin_core_agent.streaming.ws_hub import WebSocketHub


def create_api_app() -> Any:
    try:
        fastapi = importlib.import_module("fastapi")
    except Exception as exc:
        raise RuntimeError(
            "FastAPI is not installed. Install project dependencies to run the API server."
        ) from exc

    FastAPI = getattr(fastapi, "FastAPI")
    WebSocket = getattr(fastapi, "WebSocket")

    app = FastAPI(title="AadVin Core Agent")
    hub = WebSocketHub()
    runtime = default_runtime()

    @app.get("/health")
    async def health() -> dict:
        env = runtime.env_scanner.scan()
        return {"status": "ok", "python": env.python_version}

    @app.websocket("/ws/logs")
    async def ws_logs(websocket: WebSocket):
        await hub.connect(websocket)
        try:
            await hub.broadcast_json({"event": "connected"})
            while True:
                await websocket.receive_text()
        finally:
            hub.disconnect(websocket)

    return app
