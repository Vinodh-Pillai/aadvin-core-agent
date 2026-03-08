"""Phase 15: self-improving learning engine backed by workflow events DB."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class LearningEngine:
    def __init__(self, db_path: str = "aadvin_core_agent.db") -> None:
        self.db_path = Path(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS learning_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    command_hash TEXT NOT NULL,
                    environment_signature TEXT NOT NULL,
                    goal_type TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    result TEXT NOT NULL,
                    failure_signature TEXT,
                    recovery_strategy TEXT,
                    success_flag INTEGER NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )

    @staticmethod
    def hash_command(command: str) -> str:
        return hashlib.sha256(command.encode()).hexdigest()

    def record(self, *, command: str, environment_signature: str, goal_type: str, task_type: str, result: str, failure_signature: str | None, recovery_strategy: str | None, success_flag: bool) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO learning_records (command_hash, environment_signature, goal_type, task_type, result, failure_signature, recovery_strategy, success_flag, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    self.hash_command(command),
                    environment_signature,
                    goal_type,
                    task_type,
                    result,
                    failure_signature,
                    recovery_strategy,
                    1 if success_flag else 0,
                    datetime.now(tz=timezone.utc).isoformat(),
                ),
            )
            return int(cur.lastrowid)

    def suggest(self, command: str, environment_signature: str) -> dict:
        command_hash = self.hash_command(command)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT result, failure_signature, recovery_strategy, success_flag FROM learning_records WHERE command_hash = ? AND environment_signature = ? ORDER BY id DESC LIMIT 5",
                (command_hash, environment_signature),
            ).fetchall()
        return {
            "known": bool(rows),
            "recommend_success": any(r[3] == 1 for r in rows),
            "recent": [
                {
                    "result": r[0],
                    "failure_signature": r[1],
                    "recovery_strategy": r[2],
                    "success_flag": bool(r[3]),
                }
                for r in rows
            ],
        }
