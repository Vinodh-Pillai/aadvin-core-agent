"""Task DAG schema models."""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from aadvin_core_agent.core.enums import TaskStatus


class NodePreconditions(BaseModel):
    """Readiness constraints that must be true before a node executes."""

    model_config = ConfigDict(extra="forbid")

    required_artifacts: list[str] = Field(default_factory=list)
    required_files: list[str] = Field(default_factory=list)
    required_directories: list[str] = Field(default_factory=list)
    required_modules: list[str] = Field(default_factory=list)
    required_predecessors: list[str] = Field(default_factory=list)
    required_dependency_manifests: list[str] = Field(default_factory=list)
    required_environment: list[str] = Field(default_factory=list)


class NodeSubflowState(BaseModel):
    """Internal multi-agent node flow state exposed to UI."""

    model_config = ConfigDict(extra="forbid")

    planner: str = "pending"
    executor: str = "pending"
    validator: str = "pending"
    consensus: str = "idle"
    ara: str = "idle"


class NodeContract(BaseModel):
    """Optional contract metadata for contract-aware validation."""

    model_config = ConfigDict(extra="forbid")

    title: str = ""
    purpose: str = ""
    owner_agent: str = "executor"
    inputs: list[str] = Field(default_factory=list)
    expected_outputs: list[str] = Field(default_factory=list)
    validation_contract: dict[str, object] = Field(default_factory=dict)
    recovery_policy: dict[str, object] = Field(default_factory=dict)
    success_criteria: list[str] = Field(default_factory=list)


class TaskNode(BaseModel):
    """Single DAG task definition."""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    status: TaskStatus = TaskStatus.PENDING
    priority: int = Field(default=100, ge=0)
    retry_count: int = Field(default=0, ge=0)
    backtrack_count: int = Field(default=0, ge=0)
    depends_on: list[str] = Field(default_factory=list)
    children: list[str] = Field(default_factory=list)
    is_dependency_install_task: bool = False
    stage: str = "implementation"
    superseded_by: str | None = None
    blocked_reason: str | None = None
    preconditions: NodePreconditions = Field(default_factory=NodePreconditions)
    subflow: NodeSubflowState = Field(default_factory=NodeSubflowState)
    contract: NodeContract | None = None


class TaskDAG(BaseModel):
    """Collection of tasks and dependency validation."""

    model_config = ConfigDict(extra="forbid")

    goal_id: str = Field(min_length=1)
    tasks: list[TaskNode] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_references(self) -> "TaskDAG":
        task_ids = {task.task_id for task in self.tasks}
        for task in self.tasks:
            missing_dependencies = set(task.depends_on) - task_ids
            if missing_dependencies:
                missing = ", ".join(sorted(missing_dependencies))
                raise ValueError(f"Task '{task.task_id}' depends on unknown task(s): {missing}")

            missing_children = set(task.children) - task_ids
            if missing_children:
                missing = ", ".join(sorted(missing_children))
                raise ValueError(f"Task '{task.task_id}' has unknown child task(s): {missing}")
        return self
