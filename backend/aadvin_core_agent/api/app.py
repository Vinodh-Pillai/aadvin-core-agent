"""FastAPI app wiring for runtime APIs and websocket stream."""

import importlib
import json
import os
import uuid
from datetime import datetime, timezone
import sqlite3
from pathlib import Path
from typing import Any

from aadvin_core_agent.contracts.validator import ContractViolationError, validate_contract_json
from aadvin_core_agent.core.config import ExecutionConfig, LLMProviderConfig
from aadvin_core_agent.orchestration.executor import default_runtime
from aadvin_core_agent.streaming.ws_hub import WebSocketHub


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _expected_contract() -> dict[str, str]:
    return {
        "state_classification": "progressing|blocked|retrying|backtracking|requires_human_review|completed",
        "current_task_id": "string",
        "command": "string",
        "command_safety": "safe|caution|dangerous|unknown",
        "task_status": "pending|ready|in_progress|blocked|retrying|backtracking|completed|failed",
        "goal_status": "active|requires_human_review|completed|failed",
    }


def _build_curl(provider_type: str, endpoint_url: str, model_name: str, messages: list[dict[str, str]], api_key: str | None) -> str:
    normalized = provider_type.strip().lower()
    if normalized == "ollama":
        payload = {"model": model_name, "messages": messages, "stream": False}
        return (
            f"curl -sS {endpoint_url.rstrip('/')}/api/chat "
            "-H 'Content-Type: application/json' "
            f"-d '{json.dumps(payload)}'"
        )

    payload = {"model": model_name, "messages": messages, "temperature": 0}
    auth = f" -H 'Authorization: Bearer {api_key}'" if api_key else ""
    return (
        f"curl -sS {endpoint_url.rstrip('/')}/v1/chat/completions "
        "-H 'Content-Type: application/json'"
        f"{auth} "
        f"-d '{json.dumps(payload)}'"
    )


def _normalize_provider_type(provider_type: str) -> str:
    normalized = provider_type.strip().lower().replace("-", "_")
    if normalized in {"openai", "openaicompatible", "openai_compatible"}:
        return "openai_compatible"
    return normalized


def _default_config_payload() -> dict[str, Any]:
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
    CORSMiddleware = getattr(importlib.import_module("fastapi.middleware.cors"), "CORSMiddleware")
    BaseModel = getattr(pydantic, "BaseModel")
    Field = getattr(pydantic, "Field")

    class GoalCreateRequest(BaseModel):
        title: str = Field(min_length=1)
        description: str = ""

    class RunGoalRequest(BaseModel):
        goal_prompt: str
        provider_type: str | None = None
        endpoint_url: str | None = None
        model_name: str | None = None
        api_key: str | None = None
        timeout: int | None = None
        retry_count: int | None = None
        max_steps_per_goal: int | None = None
        max_retries_per_task: int | None = None
        max_backtracks_per_task: int | None = None

    class ConfigUpdateRequest(BaseModel):
        llm: dict[str, Any]
        execution: dict[str, Any]

    GoalCreateRequest.model_rebuild()
    RunGoalRequest.model_rebuild()
    ConfigUpdateRequest.model_rebuild()

    app = FastAPI(title="AadVin Core Agent")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    hub = WebSocketHub()
    runtime = default_runtime()
    goals: dict[str, dict[str, Any]] = {}
    db_path = Path("aadvin_core_agent.db")

    def _connect_db() -> sqlite3.Connection:
        return sqlite3.connect(db_path)

    def _init_goals_table() -> None:
        with _connect_db() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS goals (
                    goal_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def _init_config_table() -> None:
        with _connect_db() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runtime_config (
                    config_id INTEGER PRIMARY KEY CHECK (config_id = 1),
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            existing = conn.execute("SELECT payload_json FROM runtime_config WHERE config_id = 1").fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO runtime_config (config_id, payload_json, updated_at) VALUES (1, ?, ?)",
                    (json.dumps(_default_config_payload()), _utc_now()),
                )

    def _load_runtime_config() -> dict[str, Any]:
        with _connect_db() as conn:
            row = conn.execute("SELECT payload_json FROM runtime_config WHERE config_id = 1").fetchone()
        if not row:
            return _default_config_payload()
        return json.loads(row[0])

    def _save_runtime_config(payload: dict[str, Any]) -> dict[str, Any]:
        with _connect_db() as conn:
            conn.execute(
                """
                INSERT INTO runtime_config (config_id, payload_json, updated_at)
                VALUES (1, ?, ?)
                ON CONFLICT(config_id) DO UPDATE SET
                  payload_json=excluded.payload_json,
                  updated_at=excluded.updated_at
                """,
                (json.dumps(payload), _utc_now()),
            )
        return payload

    def _upsert_goal(goal: dict[str, Any]) -> None:
        with _connect_db() as conn:
            conn.execute(
                """
                INSERT INTO goals (goal_id, title, description, status, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(goal_id) DO UPDATE SET
                  title=excluded.title,
                  description=excluded.description,
                  status=excluded.status,
                  created_at=excluded.created_at
                """,
                (goal["goal_id"], goal["title"], goal["description"], goal["status"], goal["created_at"]),
            )

    def _load_goals() -> dict[str, dict[str, Any]]:
        with _connect_db() as conn:
            rows = conn.execute("SELECT goal_id, title, description, status, created_at FROM goals").fetchall()

        loaded: dict[str, dict[str, Any]] = {}
        for goal_id, title, description, status, created_at in rows:
            replayed = runtime.workflow_engine.replay(goal_id)
            loaded[goal_id] = {
                "goal_id": goal_id,
                "title": title,
                "description": description,
                "status": status,
                "created_at": created_at,
                "events": [
                    {
                        "id": str(item["event_id"]),
                        "timestamp": item["timestamp"],
                        "event_type": item["event_type"],
                        "source": item["payload_json"].get("source", "backend"),
                        "target": item["payload_json"].get("target", "backend"),
                        "payload": item["payload_json"],
                    }
                    for item in replayed.get("events", [])
                ],
            }
        return loaded

    _init_goals_table()
    _init_config_table()
    goals = _load_goals()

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
        _upsert_goal(goal)

    @app.get("/health")
    async def health() -> dict:
        env = runtime.env_scanner.scan()
        return {"status": "ok", "python": env.python_version}

    @app.get("/api/config/defaults")
    async def defaults() -> dict:
        return _default_config_payload()

    @app.get("/api/config")
    async def get_runtime_config() -> dict:
        return _load_runtime_config()

    @app.put("/api/config")
    async def update_runtime_config(payload: ConfigUpdateRequest = Body(...)) -> dict:
        merged = {
            "llm": {
                "provider_type": _normalize_provider_type(str(payload.llm.get("provider_type", "ollama")) or "ollama"),
                "endpoint_url": str(payload.llm.get("endpoint_url", "http://localhost:11434")).strip() or "http://localhost:11434",
                "model_name": str(payload.llm.get("model_name", "llama3.1:8b")).strip() or "llama3.1:8b",
                "api_key": payload.llm.get("api_key"),
                "timeout": max(1, int(payload.llm.get("timeout", 60))),
                "retry_count": max(0, int(payload.llm.get("retry_count", 2))),
            },
            "execution": {
                "max_steps_per_goal": max(1, int(payload.execution.get("max_steps_per_goal", 50))),
                "max_retries_per_task": max(0, int(payload.execution.get("max_retries_per_task", 3))),
                "max_backtracks_per_task": max(0, int(payload.execution.get("max_backtracks_per_task", 3))),
            },
        }
        return _save_runtime_config(merged)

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
        _upsert_goal(goal)
        append_event(
            goal_id,
            "GOAL_CREATED",
            {"title": payload.title, "description": payload.description, "source": "ui", "target": "backend"},
            source="ui",
            target="backend",
        )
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

        runtime_config = _load_runtime_config()
        resolved_provider = _normalize_provider_type(payload.provider_type or runtime_config["llm"]["provider_type"])
        resolved_endpoint = payload.endpoint_url or runtime_config["llm"]["endpoint_url"]
        resolved_model = payload.model_name or runtime_config["llm"]["model_name"]
        resolved_api_key = payload.api_key if payload.api_key is not None else runtime_config["llm"].get("api_key")
        resolved_timeout = payload.timeout if payload.timeout is not None else int(runtime_config["llm"]["timeout"])
        resolved_retry_count = payload.retry_count if payload.retry_count is not None else int(runtime_config["llm"]["retry_count"])
        resolved_max_steps = payload.max_steps_per_goal if payload.max_steps_per_goal is not None else int(runtime_config["execution"]["max_steps_per_goal"])
        resolved_max_retries = payload.max_retries_per_task if payload.max_retries_per_task is not None else int(runtime_config["execution"]["max_retries_per_task"])
        resolved_max_backtracks = payload.max_backtracks_per_task if payload.max_backtracks_per_task is not None else int(runtime_config["execution"]["max_backtracks_per_task"])

        goal["status"] = "in_progress"
        append_event(
            goal_id,
            "GOAL_RUN_REQUESTED",
            {
                "provider": resolved_provider,
                "model": resolved_model,
                "timeout": resolved_timeout,
                "execution": {
                    "max_steps_per_goal": resolved_max_steps,
                    "max_retries_per_task": resolved_max_retries,
                    "max_backtracks_per_task": resolved_max_backtracks,
                },
            },
            source="ui",
            target="backend",
        )
        contract_schema = _expected_contract()
        messages = [
            {
                "role": "system",
                "content": (
                    "You are the execution planner. Return only JSON matching this exact schema with no extra keys: "
                    f"{json.dumps(contract_schema)}"
                ),
            },
            {"role": "user", "content": payload.goal_prompt},
        ]

        llm_config = LLMProviderConfig(
            provider_type=resolved_provider,
            endpoint_url=resolved_endpoint,
            model_name=resolved_model,
            api_key=resolved_api_key,
            timeout=resolved_timeout,
            retry_count=resolved_retry_count,
        )
        _ = ExecutionConfig(
            max_steps_per_goal=resolved_max_steps,
            max_retries_per_task=resolved_max_retries,
            max_backtracks_per_task=resolved_max_backtracks,
        )

        request_curl = _build_curl(resolved_provider, resolved_endpoint, resolved_model, messages, resolved_api_key)
        append_event(
            goal_id,
            "LLM_REQUEST_SENT",
            {
                "messages": messages,
                "model": resolved_model,
                "provider": resolved_provider,
                "expected_contract": contract_schema,
                "curl": request_curl,
            },
            source="backend",
            target="llm",
        )
        await hub.broadcast_json({"event": "LLM_REQUEST_SENT", "goal_id": goal_id})

        try:
            mock_response = os.getenv("AADVIN_MOCK_LLM_RESPONSE", "").strip()
            ci_mode = os.getenv("CI", "").strip().lower() in {"1", "true", "yes"}
            if mock_response and ci_mode:
                response = {"content": mock_response, "raw": {"provider": "mock-ci"}}
                append_event(goal_id, "LLM_RESPONSE_MOCKED", {"enabled": True, "source": "CI"}, source="backend", target="backend")
            else:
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
                validated_payload = validated.model_dump()
                append_event(goal_id, "CONTRACT_VALID", validated_payload)
                goal_status = validated_payload.get("goal_status")
                if goal_status == "completed":
                    goal["status"] = "completed"
                elif goal_status == "failed":
                    goal["status"] = "failed"
                elif goal_status == "requires_human_review":
                    goal["status"] = "paused-human-review"
                else:
                    goal["status"] = "in_progress"
            except ContractViolationError as exc:
                append_event(goal_id, "CONTRACT_INVALID", {"error": str(exc), "content": content})
                goal["status"] = "failed"

        except Exception as exc:
            append_event(goal_id, "LLM_REQUEST_FAILED", {"error": str(exc)}, source="backend", target="ui")
            await hub.broadcast_json({"event": "LLM_REQUEST_FAILED", "goal_id": goal_id})
            _upsert_goal(goal)
            raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}") from exc

        _upsert_goal(goal)
        await hub.broadcast_json({"event": "GOAL_UPDATED", "goal_id": goal_id, "status": goal["status"]})
        return {"goal_id": goal_id, "status": goal["status"], "event_count": len(goal["events"])}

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
