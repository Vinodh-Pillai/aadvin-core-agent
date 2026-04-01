"""Workspace backend abstractions with host implementation."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class WorkspacePathError(ValueError):
    pass


@dataclass(slots=True)
class WorkspaceCheckpoint:
    checkpoint_id: str
    changed_files: list[str]
    metadata_path: str


class WorkspaceBackend(Protocol):
    def prepare_workspace(self, root_path: str) -> None: ...
    def validate_path(self, workspace_root: str, path: str) -> Path: ...
    def list_files(self, workspace_root: str, relative_path: str = ".") -> list[str]: ...
    def read_file(self, workspace_root: str, path: str) -> str: ...
    def write_file(self, workspace_root: str, path: str, content: str) -> None: ...
    def create_checkpoint(self, workspace_root: str, checkpoint_id: str, changed_files: list[str]) -> WorkspaceCheckpoint: ...
    def rollback_to_checkpoint(self, workspace_root: str, checkpoint: WorkspaceCheckpoint) -> None: ...


class HostWorkspaceBackend:
    def prepare_workspace(self, root_path: str) -> None:
        Path(root_path).mkdir(parents=True, exist_ok=True)

    def validate_path(self, workspace_root: str, path: str) -> Path:
        root = Path(workspace_root).resolve()
        candidate = (root / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
        if os.path.commonpath([str(root), str(candidate)]) != str(root):
            raise WorkspacePathError(f"Path escapes workspace root: {path}")
        return candidate

    def list_files(self, workspace_root: str, relative_path: str = ".") -> list[str]:
        base = self.validate_path(workspace_root, relative_path)
        return sorted(str(p.relative_to(Path(workspace_root).resolve())) for p in base.rglob("*") if p.is_file())

    def read_file(self, workspace_root: str, path: str) -> str:
        p = self.validate_path(workspace_root, path)
        return p.read_text(encoding="utf-8")

    def write_file(self, workspace_root: str, path: str, content: str) -> None:
        p = self.validate_path(workspace_root, path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    def create_checkpoint(self, workspace_root: str, checkpoint_id: str, changed_files: list[str]) -> WorkspaceCheckpoint:
        root = Path(workspace_root).resolve()
        cp_dir = root / ".aadvin_checkpoints" / checkpoint_id
        cp_dir.mkdir(parents=True, exist_ok=True)
        copied: list[str] = []
        for rel in changed_files:
            src = self.validate_path(workspace_root, rel)
            if src.exists() and src.is_file():
                target = cp_dir / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, target)
                copied.append(rel)
        metadata_path = cp_dir / "metadata.json"
        metadata_path.write_text(json.dumps({"checkpoint_id": checkpoint_id, "changed_files": copied}), encoding="utf-8")
        return WorkspaceCheckpoint(checkpoint_id=checkpoint_id, changed_files=copied, metadata_path=str(metadata_path))

    def rollback_to_checkpoint(self, workspace_root: str, checkpoint: WorkspaceCheckpoint) -> None:
        root = Path(workspace_root).resolve()
        cp_dir = root / ".aadvin_checkpoints" / checkpoint.checkpoint_id
        for rel in checkpoint.changed_files:
            src = cp_dir / rel
            if src.exists():
                dst = self.validate_path(workspace_root, rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
