"""Persistent shell session manager with robust stdout/stderr draining."""

from __future__ import annotations

import asyncio
import json
import signal
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from aadvin_core_agent.domain.models import CommandInvocation


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


@dataclass(slots=True)
class ShellSession:
    session_id: str
    workspace_root: str
    cwd: str
    env: dict[str, str]
    process: asyncio.subprocess.Process
    lock: asyncio.Lock


class PersistentShellManager:
    def __init__(self, db_path: str = "aadvin_core_agent.db") -> None:
        self.db_path = Path(db_path)
        self.sessions: dict[str, ShellSession] = {}
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS command_invocations (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    task_id TEXT,
                    command_text TEXT NOT NULL,
                    normalized_command TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    exit_code INTEGER,
                    status TEXT NOT NULL,
                    timeout_ms INTEGER NOT NULL,
                    evidence_linkage_json TEXT NOT NULL,
                    approval_required INTEGER NOT NULL,
                    approval_request_id TEXT,
                    stdout TEXT,
                    stderr TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runtime_sessions (
                    session_id TEXT PRIMARY KEY,
                    workspace_root TEXT NOT NULL,
                    cwd TEXT NOT NULL,
                    env_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    async def create_session(self, workspace_root: str, cwd: str | None = None, env: dict[str, str] | None = None) -> str:
        session_id = f"sess-{uuid.uuid4().hex[:10]}"
        process = await asyncio.create_subprocess_exec(
            "bash",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd or workspace_root,
            env=env,
        )
        shell_session = ShellSession(
            session_id=session_id,
            workspace_root=workspace_root,
            cwd=cwd or workspace_root,
            env=env or {},
            process=process,
            lock=asyncio.Lock(),
        )
        self.sessions[session_id] = shell_session
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runtime_sessions (session_id, workspace_root, cwd, env_json, status, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, workspace_root, shell_session.cwd, json.dumps(shell_session.env), "active", _utc_now()),
            )
        return session_id

    async def execute(self, session_id: str, command: str, task_id: str | None = None, timeout_ms: int = 120_000) -> CommandInvocation:
        session = self.sessions[session_id]
        marker = f"__AADVIN_DONE_{uuid.uuid4().hex}__"
        invocation = CommandInvocation(
            id=f"cmd-{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            task_id=task_id,
            command_text=command,
            normalized_command=" ".join(command.split()),
            timeout_ms=timeout_ms,
            status="running",
        )
        async with session.lock:
            assert session.process.stdin and session.process.stdout and session.process.stderr
            cmd = f"{{ {command}; }}\n__aadvin_ec=$?\nprintf '{marker}:%s\\n' \"$__aadvin_ec\"\n"
            session.process.stdin.write(cmd.encode())
            await session.process.stdin.drain()

            stdout_lines: list[str] = []
            stderr_lines: list[str] = []
            exit_code = 1
            done = asyncio.Event()

            async def _drain_stdout() -> None:
                nonlocal exit_code
                while not done.is_set():
                    line = await session.process.stdout.readline()
                    if not line:
                        break
                    decoded = line.decode(errors="replace").rstrip("\n")
                    if decoded.startswith(marker + ":"):
                        try:
                            exit_code = int(decoded.split(":", 1)[1])
                        except ValueError:
                            exit_code = 1
                        done.set()
                        break
                    stdout_lines.append(decoded)

            async def _drain_stderr() -> None:
                while not done.is_set():
                    line = await session.process.stderr.readline()
                    if not line:
                        break
                    stderr_lines.append(line.decode(errors="replace").rstrip("\n"))

            stdout_task = asyncio.create_task(_drain_stdout())
            stderr_task = asyncio.create_task(_drain_stderr())
            try:
                await asyncio.wait_for(done.wait(), timeout=timeout_ms / 1000)
            except asyncio.TimeoutError:
                await self.cancel_command(session_id)
                invocation.status = "timeout"
            finally:
                done.set()
                await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)

            invocation.ended_at = _utc_now()
            invocation.exit_code = exit_code
            if invocation.status != "timeout":
                invocation.status = "completed" if exit_code == 0 else "failed"
            self._persist_invocation(invocation, stdout="\n".join(stdout_lines), stderr="\n".join(stderr_lines))
        return invocation

    async def cancel_command(self, session_id: str) -> None:
        session = self.sessions.get(session_id)
        if session is None:
            return
        proc = session.process
        if proc.returncode is not None:
            return
        proc.send_signal(signal.SIGINT)
        try:
            await asyncio.wait_for(proc.wait(), timeout=2)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()

    def _persist_invocation(self, invocation: CommandInvocation, stdout: str, stderr: str) -> None:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO command_invocations
                (id, session_id, task_id, command_text, normalized_command, started_at, ended_at, exit_code, status, timeout_ms, evidence_linkage_json, approval_required, approval_request_id, stdout, stderr)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    invocation.id,
                    invocation.session_id,
                    invocation.task_id,
                    invocation.command_text,
                    invocation.normalized_command,
                    invocation.started_at,
                    invocation.ended_at,
                    invocation.exit_code,
                    invocation.status,
                    invocation.timeout_ms,
                    json.dumps(invocation.evidence_linkage),
                    1 if invocation.approval_required else 0,
                    invocation.approval_request_id,
                    stdout,
                    stderr if stderr else None,
                ),
            )

    def transcript(self, session_id: str) -> list[dict[str, str]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, command_text, stdout, stderr, status FROM command_invocations WHERE session_id = ? ORDER BY started_at ASC",
                (session_id,),
            ).fetchall()
        return [{"id": r[0], "command": r[1], "stdout": r[2] or "", "stderr": r[3] or "", "status": r[4]} for r in rows]

    async def close_session(self, session_id: str) -> None:
        session = self.sessions.get(session_id)
        if session is None:
            return
        if session.process.returncode is None:
            session.process.terminate()
            await session.process.wait()
        with self._conn() as conn:
            conn.execute("UPDATE runtime_sessions SET status = ?, updated_at = ? WHERE session_id = ?", ("closed", _utc_now(), session_id))
        self.sessions.pop(session_id, None)

    def mark_interrupted_sessions(self) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE runtime_sessions SET status = ?, updated_at = ? WHERE status = 'active'", ("interrupted", _utc_now()))
