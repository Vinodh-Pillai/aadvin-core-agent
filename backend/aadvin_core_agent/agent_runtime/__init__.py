from .base import BaseAgent
from .models import AgentResult, AgentTask, GoalTimelineEvent, WorkspaceState
from .registry import AgentRegistry
from .planner_agent import PlannerAgent
from .execution_agent import ExecutionAgent
from .validation_agent import ValidationAgent
from .workspace_state_agent import WorkspaceStateAgent
from .recovery_agent import RecoveryAgent
from .human_task_resolution_agent import HumanTaskResolutionAgent
from .review_agent import ReviewAgent


def build_default_registry(emitter=None) -> AgentRegistry:
    registry = AgentRegistry(emitter=emitter)
    registry.register(PlannerAgent(id="planner", name="Planner Agent", role="planner", allowed_tools=["plan", "dag"]))
    registry.register(ExecutionAgent(id="executor", name="Execution Agent", role="executor", allowed_tools=["run_command", "write_file"]))
    registry.register(ValidationAgent(id="validator", name="Validation Agent", role="validator", allowed_tools=["validate"]))
    registry.register(WorkspaceStateAgent(id="workspace_state", name="Workspace State Agent", role="workspace_state", allowed_tools=["inspect_workspace"]))
    registry.register(RecoveryAgent(id="recovery", name="Recovery Agent", role="recovery", allowed_tools=["repair_command"]))
    registry.register(HumanTaskResolutionAgent(id="human_task_resolution", name="Human Task Resolution Agent", role="human_task", allowed_tools=["resolve_human_task"]))
    registry.register(ReviewAgent(id="review", name="Review Agent", role="review", allowed_tools=["review"]))
    return registry
