"""Workspace state analysis and node readiness evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aadvin_core_agent.core.enums import TaskStatus
from aadvin_core_agent.dag.models import NodePreconditions, TaskDAG, TaskNode


@dataclass(slots=True)
class WorkspaceSnapshot:
    workspace_root: str
    project_roots: list[str]
    files: list[str]
    directories: list[str]
    source_packages: list[str]
    modules: list[str]
    dependency_manifests: list[str]
    tests: list[str]
    artifacts: list[str]
    checkpoint: dict[str, Any] | None = None
    delta_since_checkpoint: dict[str, list[str]] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "workspace_root": self.workspace_root,
            "project_roots": self.project_roots,
            "files": self.files,
            "directories": self.directories,
            "source_packages": self.source_packages,
            "modules": self.modules,
            "dependency_manifests": self.dependency_manifests,
            "tests": self.tests,
            "artifacts": self.artifacts,
            "checkpoint": self.checkpoint,
            "delta_since_checkpoint": self.delta_since_checkpoint or {"created_or_changed": [], "removed": []},
        }


class WorkspaceStateAnalyzer:
    manifest_names = {"pyproject.toml", "package.json", "requirements.txt", "Pipfile", "poetry.lock"}

    def __init__(self, workspace: Path):
        self.workspace = workspace

    def _relative(self, path: Path) -> str:
        return str(path.relative_to(self.workspace))

    def analyze(self, last_checkpoint_files: set[str] | None = None) -> WorkspaceSnapshot:
        files: list[str] = []
        directories: list[str] = []
        packages: list[str] = []
        modules: list[str] = []
        manifests: list[str] = []
        tests: list[str] = []
        artifacts: list[str] = []
        project_roots: set[str] = {str(self.workspace.resolve())}

        if self.workspace.exists():
            for path in self.workspace.rglob("*"):
                rel = self._relative(path)
                if rel.startswith(".git"):
                    continue
                if path.is_dir():
                    directories.append(rel)
                    continue
                files.append(rel)
                if path.name in self.manifest_names:
                    manifests.append(rel)
                    project_roots.add(str(path.parent.resolve()))
                if path.name == "__init__.py":
                    packages.append(str(path.parent.relative_to(self.workspace)))
                if path.suffix in {".py", ".ts", ".tsx", ".js", ".jsx"}:
                    modules.append(rel)
                if "test" in path.name.lower() or "/tests/" in f"/{rel}/":
                    tests.append(rel)
                if rel.startswith("artifacts/"):
                    artifacts.append(rel)

        created_or_changed = sorted(set(files) - (last_checkpoint_files or set()))
        removed = sorted((last_checkpoint_files or set()) - set(files))
        return WorkspaceSnapshot(
            workspace_root=str(self.workspace.resolve()),
            project_roots=sorted(project_roots),
            files=sorted(files),
            directories=sorted(directories),
            source_packages=sorted(packages),
            modules=sorted(modules),
            dependency_manifests=sorted(manifests),
            tests=sorted(tests),
            artifacts=sorted(artifacts),
            delta_since_checkpoint={"created_or_changed": created_or_changed, "removed": removed},
        )


def evaluate_node_readiness(node: TaskNode, dag: TaskDAG, snapshot: WorkspaceSnapshot) -> tuple[bool, list[str]]:
    pre: NodePreconditions = node.preconditions
    completed = {task.task_id for task in dag.tasks if task.status == TaskStatus.COMPLETED}
    missing: list[str] = []

    for dep in pre.required_predecessors:
        if dep not in completed:
            missing.append(f"missing predecessor: {dep}")
    for req in pre.required_files:
        if req not in snapshot.files:
            missing.append(f"missing file: {req}")
    for req in pre.required_directories:
        if req not in snapshot.directories:
            missing.append(f"missing directory: {req}")
    for req in pre.required_modules:
        if req not in snapshot.modules:
            missing.append(f"missing module: {req}")
    for req in pre.required_artifacts:
        if req not in snapshot.artifacts:
            missing.append(f"missing artifact: {req}")
    for req in pre.required_dependency_manifests:
        if req not in snapshot.dependency_manifests:
            missing.append(f"missing dependency manifest: {req}")
    if pre.required_environment:
        for env_key in pre.required_environment:
            if env_key == "workspace_exists" and not Path(snapshot.workspace_root).exists():
                missing.append("workspace does not exist")
    return (len(missing) == 0), missing
