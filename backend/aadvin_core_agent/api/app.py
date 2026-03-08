"""FastAPI app wiring for runtime APIs and websocket stream."""

from __future__ import annotations

import importlib
import uuid
from datetime import datetime, timezone
from typing import Any

from aadvin_core_agent.contracts.validator import ContractViolationError, validate_contract_json
from aadvin_core_agent.core.config import ExecutionConfig, LLMProviderConfig
from aadvin_core_agent.orchestration.executor import default_runtime
from aadvin_core_agent.streaming.ws_hub import WebSocketHub


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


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

    app = FastAPI(title="AadVin Core Agent")
    hub = WebSocketHub()
    runtime = default_runtime()
    goals: dict[str, dict[str, Any]] = {}

    def append_event(goal_id: str, event_type: str, payload: dict[str, Any], *, source: str = "backend", target: str = "backend") -> None:
        goal = goals.get(goal_id)
        if not goal:
            return
        event = {
            "id": str(uuid.uuid4()),
            "timestamp": _utc_now(),
            "event_type": event_type,
            "source": source,
            "target": target,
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
                {"id": "task-2", "label": "Execute command"},
            ],
            "edges": [{"source": "goal", "target": "task-1"}, {"source": "task-1", "target": "task-2"}],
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
        messages = [
            {"role": "system", "content": "Respond in strict JSON contract only."},
            {"role": "user", "content": payload.goal_prompt},
        ]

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

        append_event(
            goal_id,
            "LLM_REQUEST_SENT",
            {"messages": messages, "model": payload.model_name, "provider": payload.provider_type},
            source="backend",
            target="llm",
        )
        await hub.broadcast_json({"event": "LLM_REQUEST_SENT", "goal_id": goal_id})

        try:
            response = await runtime.model_orchestrator.route_request(messages=messages, config=llm_config)
            append_event(
                goal_id,
                "LLM_RESPONSE_RECEIVED",
                {"content": response.get("content", ""), "raw": response.get("raw", {})},
                source="llm",
                target="backend",
            )
            content = response.get("content", "")
            try:
                validated = validate_contract_json(content)
                append_event(goal_id, "CONTRACT_VALID", validated.model_dump())
                goal["status"] = "completed"
            except ContractViolationError as exc:
                append_event(goal_id, "CONTRACT_INVALID", {"error": str(exc), "content": content})

        except Exception as exc:
            append_event(goal_id, "LLM_REQUEST_FAILED", {"error": str(exc)}, source="backend", target="ui")
            await hub.broadcast_json({"event": "LLM_REQUEST_FAILED", "goal_id": goal_id})
            raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}") from exc

        await hub.broadcast_json({"event": "GOAL_UPDATED", "goal_id": goal_id, "status": goal["status"]})
        return {"goal_id": goal_id, "status": goal["status"], "event_count": len(goal["events"]) }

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
