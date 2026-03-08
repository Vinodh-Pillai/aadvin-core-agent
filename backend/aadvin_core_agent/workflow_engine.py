"""Phase 4.5: Durable workflow engine with event sourcing."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class WorkflowEvent:
    event_id: int
    goal_id: str
    task_id: str | None
    agent_id: str | None
    event_type: str
    payload_json: dict[str, Any]
    timestamp: str


class WorkflowEngine:
    def __init__(self, db_path: str = "aadvin_core_agent.db") -> None:
        self.db_path = Path(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal_id TEXT NOT NULL,
                    task_id TEXT,
                    agent_id TEXT,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )

    def append_event(self, goal_id: str, event_type: str, payload: dict[str, Any], task_id: str | None = None, agent_id: str | None = None) -> int:
        ts = datetime.now(tz=timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO events (goal_id, task_id, agent_id, event_type, payload_json, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
                (goal_id, task_id, agent_id, event_type, json.dumps(payload), ts),
            )
            return int(cur.lastrowid)

    def replay(self, goal_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT event_id, goal_id, task_id, agent_id, event_type, payload_json, timestamp FROM events WHERE goal_id = ? ORDER BY event_id ASC",
                (goal_id,),
            ).fetchall()

        events = [
            WorkflowEvent(
                event_id=r[0],
                goal_id=r[1],
                task_id=r[2],
                agent_id=r[3],
                event_type=r[4],
                payload_json=json.loads(r[5]),
                timestamp=r[6],
            )
            for r in rows
        ]
        return {"goal_id": goal_id, "events": [asdict(e) for e in events], "event_count": len(events)}
