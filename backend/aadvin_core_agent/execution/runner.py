"""Phase 5: Async command runner with retries/backtracks metadata."""

from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass

from aadvin_core_agent.execution.repeat_detector import RepeatedCommandDetector
from aadvin_core_agent.execution.safety import is_command_allowed


@dataclass(slots=True)
class CommandResult:
    command: str
    stdout: str
    stderr: str
    exit_code: int
    execution_time: float
    retry_count: int
    backtrack_count: int
    failure_signature: str | None
    recovery_cluster_id: str | None


class CommandRunner:
    def __init__(self, timeout_seconds: int = 180):
        self.timeout_seconds = timeout_seconds
        self.repeat_detector = RepeatedCommandDetector()

    async def run(self, command: str, retry_count: int = 0, backtrack_count: int = 0) -> CommandResult:
        allowed, reason = is_command_allowed(command)
        if not allowed:
            return CommandResult(command, "", f"Blocked by guardrail: {reason}", 126, 0.0, retry_count, backtrack_count, "guardrail_block", "safety")
        if self.repeat_detector.is_repeated(command):
            return CommandResult(command, "", "Blocked repeated command loop", 127, 0.0, retry_count, backtrack_count, "repeated_command", "loop")

        started = time.perf_counter()
        proc = await asyncio.create_subprocess_shell(command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=self.timeout_seconds)
            code = proc.returncode or 0
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            out, err, code = b"", b"Command timed out", 124

        duration = time.perf_counter() - started
        stderr = err.decode(errors="replace")
        failure_signature = None if code == 0 else hashlib.sha256(stderr.encode()).hexdigest()[:16]
        return CommandResult(command, out.decode(errors="replace"), stderr, code, duration, retry_count, backtrack_count, failure_signature, "default")
