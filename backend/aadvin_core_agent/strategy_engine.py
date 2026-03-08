"""Phase 16: reusable strategy engine."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class StrategyEngine:
    def __init__(self, db_path: str = "aadvin_core_agent.db") -> None:
        self.db_path = Path(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS strategies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal_type TEXT NOT NULL,
                    strategy_dag TEXT NOT NULL,
                    success_count INTEGER NOT NULL DEFAULT 0,
                    last_used TEXT NOT NULL
                )
                """
            )

    @staticmethod
    def _goal_type(goal: str) -> str:
        return goal.strip().lower().split(" ")[0] if goal.strip() else "general"

    def match_goal(self, goal_text: str) -> dict[str, Any]:
        goal_type = self._goal_type(goal_text)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT strategy_dag, success_count FROM strategies WHERE goal_type = ? ORDER BY success_count DESC, id DESC LIMIT 1",
                (goal_type,),
            ).fetchone()
        if not row:
            return {"matched": False, "goal_type": goal_type}
        return {"matched": True, "goal_type": goal_type, "strategy_dag": row[0], "success_count": row[1]}

    def record_success(self, goal_text: str, strategy_dag: str) -> dict[str, Any]:
        goal_type = self._goal_type(goal_text)
        with self._connect() as conn:
            row = conn.execute("SELECT id, success_count FROM strategies WHERE goal_type = ? AND strategy_dag = ?", (goal_type, strategy_dag)).fetchone()
            now = datetime.now(tz=timezone.utc).isoformat()
            if row:
                new_count = row[1] + 1
                conn.execute("UPDATE strategies SET success_count = ?, last_used = ? WHERE id = ?", (new_count, now, row[0]))
            else:
                new_count = 1
                conn.execute(
                    "INSERT INTO strategies (goal_type, strategy_dag, success_count, last_used) VALUES (?, ?, ?, ?)",
                    (goal_type, strategy_dag, new_count, now),
                )
        return {"goal_type": goal_type, "success_count": new_count, "promoted": new_count >= 3}
