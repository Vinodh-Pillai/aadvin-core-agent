"""Phase 10: WebSocket log streaming hub."""

from __future__ import annotations

from typing import Any


class WebSocketHub:
    def __init__(self) -> None:
        self._clients: set[Any] = set()

    async def connect(self, websocket: Any) -> None:
        await websocket.accept()
        self._clients.add(websocket)

    def disconnect(self, websocket: Any) -> None:
        self._clients.discard(websocket)

    async def broadcast_json(self, message: dict) -> None:
        disconnected: list[Any] = []
        for client in self._clients:
            try:
                await client.send_json(message)
            except Exception:
                disconnected.append(client)
        for client in disconnected:
            self.disconnect(client)
