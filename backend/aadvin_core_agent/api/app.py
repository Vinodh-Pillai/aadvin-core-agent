"""FastAPI app wiring for runtime APIs and websocket stream."""

from __future__ import annotations

import importlib
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from aadvin_core_agent.contracts.validator import (
    ContractViolationError,
    regeneration_prompt,
    validate_contract_json,
)
from aadvin_core_agent.core.config import ExecutionConfig, LLMProviderConfig
from aadvin_core_agent.core.enums import CommandSafety, GoalStatus, StateClassification, TaskStatus
from aadvin_core_agent.orchestration.executor import default_runtime
from aadvin_core_agent.streaming.ws_hub import WebSocketHub


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _contract_instruction_message() -> str:
    state_values = ", ".join(e.value for e in StateClassification)
    safety_values = ", ".join(e.value for e in CommandSafety)
    task_values = ", ".join(e.value for e in TaskStatus)
    goal_values = ", ".join(e.value for e in GoalStatus)
    return (
        "You are the executor planner. Reply with JSON ONLY (no markdown, no prose). "
        "Required object keys exactly: state_classification, current_task_id, command, command_safety, task_status, goal_status. "
        f"Allowed state_classification: [{state_values}]. "
        f"Allowed command_safety: [{safety_values}]. "
        f"Allowed task_status: [{task_values}]. "
        f"Allowed goal_status: [{goal_values}]. "
        "current_task_id and command must be non-empty strings. No extra keys."
    )


def _event_tags(event_type: str, source: str, target: str, payload: dict[str, Any]) -> list[str]:
    tags: set[str] = {"other"}
    event_upper = event_type.upper()
    if "LLM" in event_upper or source == "llm" or target == "llm":
        tags.add("llm")
    if source == "backend" or target == "backend":
        tags.add("backend")
    command_text = str(payload.get("command", "")).lower()
    if any(token in command_text for token in (" install ", "pip install", "apt install", "npm install", "brew install")):
        tags.add("installation")
    if event_upper.startswith("COMMAND_"):
        tags.add("command")
    return sorted(tags)


def create_api_app() -> Any:
    try:
        fastapi = importlib.import_module("fastapi")
        pydantic = importlib.import_module("pydantic")
    except Exception as exc:
        raise RuntimeError(
            "FastAPI is not installed. Install project dependencies to run the API server."
        ) from exc

    FastAPI = getattr(fastapi, "FastAPI")
    HTTPException = getattr(fastapi, "HTTPException")
    WebSocket = getattr(fastapi, "WebSocket")
    Body = getattr(fastapi, "Body")
    BaseModel = getattr(pydantic, "BaseModel")
    Field = getattr(pydantic, "Field")

    class GoalCreateRequest(BaseModel):
        title: str = Field(min_length=1)
        description: str = ""

    class RunGoalRequest(BaseModel):
        goal_prompt: str
        provider_type: str = "ollama"
        endpoint_url: str = "http://localhost:11434"
        model_name: str = "llama3.1:8b"
        api_key: str | None = None
        timeout: int = 60
        retry_count: int = 2
        max_steps_per_goal: int = 50
        max_retries_per_task: int = 3
        max_backtracks_per_task: int = 3
        max_regenerations: int = 2
        execute_local_command: bool = False

    app = FastAPI(title="AadVin Core Agent")
    hub = WebSocketHub()
    runtime = default_runtime()
    goals: dict[str, dict[str, Any]] = {}

    def append_event(
        goal_id: str,
        event_type: str,
        payload: dict[str, Any],
        *,
        source: str = "backend",
        target: str = "backend",
    ) -> None:
        goal = goals.get(goal_id)
        if not goal:
            return
        event = {
            "id": str(uuid.uuid4()),
            "timestamp": _utc_now(),
            "event_type": event_type,
            "source": source,
            "target": target,
            "tags": _event_tags(event_type, source, target, payload),
            "payload": payload,
        }
        goal["events"].append(event)
        runtime.workflow_engine.append_event(goal_id, event_type, event)

    @app.get("/health")
    async def health() -> dict:
        env = runtime.env_scanner.scan()
        return {"status": "ok", "python": env.python_version}

    @app.get("/api/config/defaults")
    async def defaults() -> dict:
        return {
            "llm": {
                "provider_type": "ollama",
                "endpoint_url": "http://localhost:11434",
                "model_name": "llama3.1:8b",
                "api_key": None,
                "timeout": 60,
                "retry_count": 2,
            },
            "execution": {
                "max_steps_per_goal": 50,
                "max_retries_per_task": 3,
                "max_backtracks_per_task": 3,
                "max_regenerations": 2,
                "execute_local_command": False,
            },
        }

    @app.get("/api/goals")
    async def list_goals() -> dict:
        return {
            "goals": [
                {
                    "goal_id": g["goal_id"],
                    "title": g["title"],
                    "description": g["description"],
                    "status": g["status"],
                    "created_at": g["created_at"],
                }
                for g in goals.values()
            ]
        }

    @app.post("/api/goals")
    async def create_goal(payload: GoalCreateRequest = Body(...)) -> dict:
        goal_id = f"goal-{uuid.uuid4().hex[:8]}"
        goal = {
            "goal_id": goal_id,
            "title": payload.title,
            "description": payload.description,
            "status": "queued",
            "created_at": _utc_now(),
            "events": [],
        }
        goals[goal_id] = goal
        append_event(goal_id, "GOAL_CREATED", {"title": payload.title}, source="ui", target="backend")
        await hub.broadcast_json({"event": "GOAL_CREATED", "goal_id": goal_id})
        return goal

    @app.get("/api/goals/{goal_id}")
    async def get_goal(goal_id: str) -> dict:
        goal = goals.get(goal_id)
        if not goal:
            raise HTTPException(status_code=404, detail="Goal not found")
        in_progress = goal["status"] == "in_progress"
        dag = {
            "nodes": [
                {"id": "goal", "label": goal["title"]},
                {"id": "task-1", "label": "Analyze goal"},
                {"id": "task-2", "label": "Command proposal"},
                {"id": "task-3", "label": "Command execution"},
            ],
            "edges": [
                {"source": "goal", "target": "task-1"},
                {"source": "task-1", "target": "task-2"},
                {"source": "task-2", "target": "task-3"},
            ],
            "status": "running" if in_progress else goal["status"],
        }
        return {**goal, "dag": dag}

    @app.get("/api/goals/{goal_id}/events")
    async def get_goal_events(goal_id: str) -> dict:
        goal = goals.get(goal_id)
        if not goal:
            raise HTTPException(status_code=404, detail="Goal not found")
        return {"goal_id": goal_id, "events": goal["events"]}

    @app.post("/api/goals/{goal_id}/run")
    async def run_goal(goal_id: str, payload: RunGoalRequest = Body(...)) -> dict:
        goal = goals.get(goal_id)
        if not goal:
            raise HTTPException(status_code=404, detail="Goal not found")

        goal["status"] = "in_progress"

        llm_config = LLMProviderConfig(
            provider_type=payload.provider_type,
            endpoint_url=payload.endpoint_url,
            model_name=payload.model_name,
            api_key=payload.api_key,
            timeout=payload.timeout,
            retry_count=payload.retry_count,
        )
        _ = ExecutionConfig(
            max_steps_per_goal=payload.max_steps_per_goal,
            max_retries_per_task=payload.max_retries_per_task,
            max_backtracks_per_task=payload.max_backtracks_per_task,
        )

        messages: list[dict[str, str]] = [
            {"role": "system", "content": _contract_instruction_message()},
            {"role": "user", "content": payload.goal_prompt},
        ]

        append_event(
            goal_id,
            "LLM_REQUEST_SENT",
            {"messages": messages, "model": payload.model_name, "provider": payload.provider_type},
            source="backend",
            target="llm",
        )
        await hub.broadcast_json({"event": "LLM_REQUEST_SENT", "goal_id": goal_id})

        contract = None
        llm_content = ""
        for attempt in range(payload.max_regenerations + 1):
            try:
                response = await runtime.model_orchestrator.route_request(messages=messages, config=llm_config)
            except Exception as exc:
                append_event(goal_id, "LLM_REQUEST_FAILED", {"error": str(exc)}, source="backend", target="ui")
                await hub.broadcast_json({"event": "LLM_REQUEST_FAILED", "goal_id": goal_id})
                raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}") from exc

            llm_content = response.get("content", "")
            append_event(
                goal_id,
                "LLM_RESPONSE_RECEIVED",
                {"content": llm_content, "raw": response.get("raw", {}), "attempt": attempt + 1},
                source="llm",
                target="backend",
            )

            try:
                contract = validate_contract_json(llm_content)
                append_event(goal_id, "CONTRACT_VALID", contract.model_dump())
                break
            except ContractViolationError as exc:
                append_event(goal_id, "CONTRACT_INVALID", {"error": str(exc), "content": llm_content, "attempt": attempt + 1})
                if attempt >= payload.max_regenerations:
                    break
                messages.append({"role": "assistant", "content": llm_content})
                messages.append({"role": "user", "content": regeneration_prompt(str(exc))})
                append_event(
                    goal_id,
                    "LLM_REGENERATION_REQUESTED",
                    {"reason": str(exc), "attempt": attempt + 2},
                    source="backend",
                    target="llm",
                )

        if contract and payload.execute_local_command:
            append_event(
                goal_id,
                "COMMAND_EXECUTION_STARTED",
                {"command": contract.command, "task_id": contract.current_task_id},
                source="backend",
                target="local-shell",
            )
            result = await runtime.command_runner.run(contract.command)
            append_event(
                goal_id,
                "COMMAND_RESULT",
                {"task_id": contract.current_task_id, **asdict(result)},
                source="local-shell",
                target="backend",
            )

        goal["status"] = "completed" if contract else "failed"
        await hub.broadcast_json({"event": "GOAL_UPDATED", "goal_id": goal_id, "status": goal["status"]})
        return {
            "goal_id": goal_id,
            "status": goal["status"],
            "event_count": len(goal["events"]),
            "contract_valid": bool(contract),
            "execute_local_command": payload.execute_local_command,
        }

    @app.websocket("/ws/logs")
    async def ws_logs(websocket: WebSocket):
        await hub.connect(websocket)
        try:
            await hub.broadcast_json({"event": "connected"})
            while True:
                await websocket.receive_text()
        finally:
            hub.disconnect(websocket)

    return app
