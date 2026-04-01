"""Tool registry/executor with workspace-scoped file tools."""

from __future__ import annotations

import difflib
import fnmatch
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from aadvin_core_agent.domain.models import PermissionDecision
from aadvin_core_agent.runtime.permission_engine import PermissionEngine
from aadvin_core_agent.runtime.workspace_backend import HostWorkspaceBackend


ToolHandler = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(slots=True)
class ToolDefinition:
    name: str
    description: str
    mutating: bool
    handler: ToolHandler


@dataclass(slots=True)
class ToolInvocationRecord:
    tool_name: str
    status: str
    payload: dict[str, Any]
    result: dict[str, Any] | None = None
    error: str | None = None


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        self._tools[tool.name] = tool

    def get(self, tool_name: str) -> ToolDefinition:
        if tool_name not in self._tools:
            raise KeyError(f"Unknown tool: {tool_name}")
        return self._tools[tool_name]


class ToolExecutor:
    def __init__(self, registry: ToolRegistry, permissions: PermissionEngine) -> None:
        self.registry = registry
        self.permissions = permissions

    def execute(self, tool_name: str, payload: dict[str, Any], *, enabled_tools: set[str] | None = None) -> ToolInvocationRecord:
        if enabled_tools is not None and tool_name not in enabled_tools:
            return ToolInvocationRecord(tool_name, "denied", payload, error="Tool disabled by policy")
        tool = self.registry.get(tool_name)
        decision = self.permissions.evaluate_tool_invocation(tool_name, payload)
        if decision.decision == PermissionDecision.DENY:
            return ToolInvocationRecord(tool_name, "denied", payload, error=decision.reason)
        if decision.decision == PermissionDecision.REQUIRE_HUMAN:
            return ToolInvocationRecord(tool_name, "waiting_approval", payload, error=decision.reason)
        try:
            result = tool.handler(payload)
            return ToolInvocationRecord(tool_name, "completed", payload, result=result)
        except Exception as exc:  # noqa: BLE001
            return ToolInvocationRecord(tool_name, "failed", payload, error=str(exc))


class WorkspaceToolset:
    def __init__(self, workspace_root: str) -> None:
        self.workspace_root = workspace_root
        self.backend = HostWorkspaceBackend()
        self.backend.prepare_workspace(workspace_root)

    def register_into(self, registry: ToolRegistry) -> None:
        registry.register(ToolDefinition("read_file", "Read file chunk", False, self.read_file))
        registry.register(ToolDefinition("write_file", "Write file with diff", True, self.write_file))
        registry.register(ToolDefinition("edit_file", "Edit file by find/replace", True, self.edit_file))
        registry.register(ToolDefinition("grep_files", "Search files by regex", False, self.grep_files))
        registry.register(ToolDefinition("glob_files", "Glob files", False, self.glob_files))
        registry.register(ToolDefinition("list_tree", "List tree", False, self.list_tree))
        registry.register(ToolDefinition("stat_path", "Stat path", False, self.stat_path))
        registry.register(ToolDefinition("create_directory", "Create directory", True, self.create_directory))
        registry.register(ToolDefinition("read_notebook", "Read notebook json", False, self.read_notebook))
        registry.register(ToolDefinition("edit_notebook", "Patch notebook cell", True, self.edit_notebook))

    def read_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = str(payload["path"])
        offset = int(payload.get("offset", 0))
        limit = int(payload.get("limit", 4096))
        content = self.backend.read_file(self.workspace_root, path)
        return {"path": path, "offset": offset, "limit": limit, "content": content[offset: offset + limit]}

    def write_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = str(payload["path"])
        content = str(payload.get("content", ""))
        before = ""
        file_path = self.backend.validate_path(self.workspace_root, path)
        if file_path.exists():
            before = file_path.read_text(encoding="utf-8")
        diff = "\n".join(difflib.unified_diff(before.splitlines(), content.splitlines(), fromfile=f"a/{path}", tofile=f"b/{path}", lineterm=""))
        self.backend.write_file(self.workspace_root, path, content)
        return {"path": path, "diff": diff}

    def edit_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = str(payload["path"])
        find = str(payload.get("find", ""))
        replace = str(payload.get("replace", ""))
        content = self.backend.read_file(self.workspace_root, path)
        if find and find not in content:
            raise ValueError("find pattern not present")
        new_content = content.replace(find, replace)
        self.backend.write_file(self.workspace_root, path, new_content)
        return {"path": path, "replacements": content.count(find)}

    def grep_files(self, payload: dict[str, Any]) -> dict[str, Any]:
        pattern = re.compile(str(payload["pattern"]))
        results: list[dict[str, Any]] = []
        for rel in self.backend.list_files(self.workspace_root):
            text = self.backend.read_file(self.workspace_root, rel)
            for idx, line in enumerate(text.splitlines(), start=1):
                if pattern.search(line):
                    results.append({"path": rel, "line": idx, "text": line})
        return {"matches": results}

    def glob_files(self, payload: dict[str, Any]) -> dict[str, Any]:
        pattern = str(payload.get("pattern", "*"))
        matches = [rel for rel in self.backend.list_files(self.workspace_root) if fnmatch.fnmatch(rel, pattern)]
        return {"matches": matches}

    def list_tree(self, payload: dict[str, Any]) -> dict[str, Any]:
        base = self.backend.validate_path(self.workspace_root, str(payload.get("path", ".")))
        nodes: list[str] = []
        for p in sorted(base.rglob("*")):
            nodes.append(str(p.relative_to(Path(self.workspace_root).resolve())))
        return {"nodes": nodes}

    def stat_path(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = self.backend.validate_path(self.workspace_root, str(payload["path"]))
        stat = path.stat()
        return {"exists": path.exists(), "is_file": path.is_file(), "is_dir": path.is_dir(), "size": stat.st_size}

    def create_directory(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = self.backend.validate_path(self.workspace_root, str(payload["path"]))
        path.mkdir(parents=True, exist_ok=True)
        return {"created": str(path)}

    def read_notebook(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = str(payload["path"])
        content = self.backend.read_file(self.workspace_root, path)
        notebook = json.loads(content)
        return {"path": path, "cells": notebook.get("cells", [])}

    def edit_notebook(self, payload: dict[str, Any]) -> dict[str, Any]:
        path = str(payload["path"])
        idx = int(payload.get("cell_index", 0))
        source = payload.get("source", [])
        notebook = json.loads(self.backend.read_file(self.workspace_root, path))
        notebook.setdefault("cells", [])[idx]["source"] = source
        self.backend.write_file(self.workspace_root, path, json.dumps(notebook, indent=2))
        return {"path": path, "updated_cell": idx}
