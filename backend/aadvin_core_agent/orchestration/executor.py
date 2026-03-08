"""Coordinator that wires key engines for goal execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aadvin_core_agent.agents.child_agents import ChildAgentManager
from aadvin_core_agent.contracts.validator import ContractViolationError, validate_contract_json
from aadvin_core_agent.core.context_manager import ContextManager, ContextSnapshot
from aadvin_core_agent.environment_scanner import EnvironmentScanner
from aadvin_core_agent.execution.runner import CommandRunner
from aadvin_core_agent.human_review.policy import should_require_human_review
from aadvin_core_agent.learning_engine import LearningEngine
from aadvin_core_agent.model_orchestrator import ModelOrchestrator
from aadvin_core_agent.strategy_engine import StrategyEngine
from aadvin_core_agent.workflow_engine import WorkflowEngine


@dataclass
class ExecutionRuntime:
    model_orchestrator: ModelOrchestrator
    workflow_engine: WorkflowEngine
    command_runner: CommandRunner
    context_manager: ContextManager
    learning_engine: LearningEngine
    strategy_engine: StrategyEngine
    child_agents: ChildAgentManager
    env_scanner: EnvironmentScanner


class GoalExecutor:
    def __init__(self, runtime: ExecutionRuntime):
        self.runtime = runtime

    async def execute_llm_step(self, *, goal_id: str, llm_config: Any, messages: list[dict[str, str]]) -> dict[str, Any]:
        reply = await self.runtime.model_orchestrator.route_request(messages=messages, config=llm_config)
        raw = reply.get("content", "{}")
        try:
            contract = validate_contract_json(raw)
        except ContractViolationError as exc:
            self.runtime.workflow_engine.append_event(goal_id, "CONTRACT_VIOLATION", {"error": str(exc)})
            return {"status": "regenerate", "reason": str(exc)}

        self.runtime.workflow_engine.append_event(goal_id, "COMMAND_PROPOSED", contract.model_dump())
        result = await self.runtime.command_runner.run(contract.command)
        self.runtime.workflow_engine.append_event(goal_id, "COMMAND_RESULT", result.__dict__, task_id=contract.current_task_id)

        decision = should_require_human_review(
            steps=1,
            retries=result.retry_count,
            backtracks=result.backtrack_count,
            max_steps=50,
            max_retries=3,
            max_backtracks=3,
            unsafe_command=result.exit_code == 126,
            repeated_loop=result.exit_code == 127,
        )

        return {
            "contract": contract.model_dump(),
            "command_result": result.__dict__,
            "human_review": decision.__dict__,
        }


def default_runtime(db_path: str = "aadvin_core_agent.db") -> ExecutionRuntime:
    return ExecutionRuntime(
        model_orchestrator=ModelOrchestrator(),
        workflow_engine=WorkflowEngine(db_path=db_path),
        command_runner=CommandRunner(),
        context_manager=ContextManager(),
        learning_engine=LearningEngine(db_path=db_path),
        strategy_engine=StrategyEngine(db_path=db_path),
        child_agents=ChildAgentManager(),
        env_scanner=EnvironmentScanner(),
    )
