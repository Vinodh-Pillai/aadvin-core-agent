"""Phase 3: Environment scanner and capability detection."""

from __future__ import annotations

import platform
import shutil
from dataclasses import dataclass


@dataclass(slots=True)
class EnvironmentSnapshot:
    os: str
    python_version: str
    has_git: bool
    has_node: bool
    has_npm: bool
    has_pip: bool


class EnvironmentScanner:
    def scan(self) -> EnvironmentSnapshot:
        return EnvironmentSnapshot(
            os=platform.platform(),
            python_version=platform.python_version(),
            has_git=shutil.which("git") is not None,
            has_node=shutil.which("node") is not None,
            has_npm=shutil.which("npm") is not None,
            has_pip=shutil.which("pip") is not None,
        )
