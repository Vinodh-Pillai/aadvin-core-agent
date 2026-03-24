"""FastAPI app wiring for runtime APIs and websocket stream."""

import asyncio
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
from aadvin_core_agent.dag.evolution import evolve_dag
from aadvin_core_agent.dag.models import TaskDAG, TaskNode
from aadvin_core_agent.llm.prompts import MachineContext, build_system_prompt
from aadvin_core_agent.llm.service import LLMService
from aadvin_core_agent.orchestration.executor import default_runtime
from aadvin_core_agent.orchestration.node_runtime import NodeExecutionRuntime, create_goal_workspace
from aadvin_core_agent.persistence.database import DAGVersion, HumanTaskRecord, NodeAttemptRecord, make_session_factory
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
    llm_service = LLMService()
    session_factory = make_session_factory()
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

    @app.get("/api/llm/health")
    async def llm_health() -> dict:
        runtime_config = _load_runtime_config()
        llm_config = LLMProviderConfig(
            provider_type=_normalize_provider_type(runtime_config["llm"]["provider_type"]),
            endpoint_url=runtime_config["llm"]["endpoint_url"],
            model_name=runtime_config["llm"]["model_name"],
            api_key=runtime_config["llm"].get("api_key"),
            timeout=int(runtime_config["llm"]["timeout"]),
            retry_count=int(runtime_config["llm"]["retry_count"]),
        )
        return await llm_service.health(llm_config)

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
        resolved_max_retries = payload.max_retries_per_task if payload.max_retries_per_task is not None else int(runtime_config["execution"]["max_retries_per_task"])

        goal["status"] = "in_progress"
        await hub.broadcast_json({"event": "GOAL_STARTED", "goal_id": goal_id})
        append_event(goal_id, "GOAL_STARTED", {"goal_id": goal_id, "title": goal["title"]})

        machine_context = MachineContext(
            os=("windows" if os.name == "nt" else "linux"),
            shell=("powershell" if os.name == "nt" else "bash"),
            workspace=str(Path.cwd()),
            tools={
                "python": runtime.env_scanner.scan().python_version,
                "node": "available" if runtime.env_scanner.scan().has_node else "missing",
                "git": runtime.env_scanner.scan().has_git,
            },
        )
        planner_prompt = build_system_prompt("dag_planner", machine_context)
        messages = [{"role": "system", "content": planner_prompt}, {"role": "user", "content": payload.goal_prompt}]

        llm_config = LLMProviderConfig(
            provider_type=resolved_provider,
            endpoint_url=resolved_endpoint,
            model_name=resolved_model,
            api_key=resolved_api_key,
            timeout=resolved_timeout,
            retry_count=resolved_retry_count,
        )

        llm_result = await llm_service.run_json(messages=messages, config=llm_config, task_type="dag_planner")
        append_event(goal_id, "LLM_RESPONSE_RECEIVED", {"raw": llm_result.get("raw", ""), "parsed": llm_result.get("parsed")})

        parsed = llm_result.get("parsed") or {}
        suggested_nodes = parsed.get("nodes") if isinstance(parsed, dict) else None
        if not isinstance(suggested_nodes, list) or not suggested_nodes:
            suggested_nodes = [{"node_id": "node-1", "title": "command_success", "depends_on": [], "executor": "run_command", "validator": "command_success", "input": {"command": payload.goal_prompt}}]

        tasks: list[TaskNode] = []
        for item in suggested_nodes:
            node_id = str(item.get("node_id", f"node-{len(tasks)+1}"))
            title = str(item.get("validator", "command_success"))
            desc = str(item.get("input", {}).get("command", payload.goal_prompt))
            tasks.append(TaskNode(task_id=node_id, title=title, description=desc, depends_on=[str(x) for x in item.get("depends_on", [])]))

        dag = TaskDAG(goal_id=goal_id, tasks=tasks)

        planning = create_goal_workspace(goal_id)
        planning.write_dag_version(1, dag, "initial DAG generated")
        planning.commit_planning("dag-v1: initial DAG")
        append_event(goal_id, "DAG_UPDATED", {"goal_id": goal_id, "version": 1, "reason": "initial DAG generated"})
        await hub.broadcast_json({"event": "DAG_UPDATED", "goal_id": goal_id, "version": 1})

        def emit_runtime(event_type: str, body: dict[str, Any]) -> None:
            append_event(goal_id, event_type, body)
            asyncio.create_task(hub.broadcast_json({"event": event_type, "goal_id": goal_id, **body}))

        runtime_loop = NodeExecutionRuntime(
            goal_id=goal_id,
            dag=dag,
            workspace=planning.code_repo,
            planning_manager=planning,
            max_attempts_per_node=max(1, resolved_max_retries + 1),
            event_callback=emit_runtime,
        )
        result = runtime_loop.run_ready_nodes()

        with session_factory() as session:
            session.add(DAGVersion(goal_id=goal_id, version=1, reason="initial DAG generated", dag_json=dag.model_dump(mode="json")))
            for attempt in result["attempts"]:
                session.add(NodeAttemptRecord(goal_id=goal_id, node_id=attempt["node_id"], attempt_number=attempt["attempt"], action_json=attempt["action"], result_json=attempt["result"], validator_json=attempt["validator"]))
            for human in result["human_tasks"]:
                session.add(HumanTaskRecord(goal_id=goal_id, node_id=human["node_id"], reason=human["reason"], status=human["status"]))
            session.commit()

        for attempt in result["attempts"]:
            await hub.broadcast_json({"event": "NODE_ATTEMPT", "goal_id": goal_id, "node_id": attempt["node_id"], "attempt": attempt["attempt"]})
            await hub.broadcast_json({"event": "VALIDATION_RESULT", "goal_id": goal_id, "node_id": attempt["node_id"], "validator": attempt["validator"]})
        for human in result["human_tasks"]:
            await hub.broadcast_json({"event": "HUMAN_TASK_CREATED", "goal_id": goal_id, "node_id": human["node_id"], "reason": human["reason"]})

        if result["human_tasks"]:
            goal["status"] = "paused-human-review"
            evolution = evolve_dag(dag, "modify_node", result["human_tasks"][0]["node_id"], {"status": "blocked"}, f"changed approach due to repeated failure in node {result['human_tasks'][0]['node_id']}")
            if evolution.changed:
                planning.write_dag_version(2, evolution.dag, evolution.reason)
                planning.commit_planning(f"dag-v2: changed approach due to repeated failure in node {result['human_tasks'][0]['node_id']}")
                append_event(goal_id, "DAG_UPDATED", {"goal_id": goal_id, "version": 2, "reason": evolution.reason})
                await hub.broadcast_json({"event": "DAG_UPDATED", "goal_id": goal_id, "version": 2})
        else:
            goal["status"] = "completed"

        _upsert_goal(goal)
        await hub.broadcast_json({"event": "GOAL_UPDATED", "goal_id": goal_id, "status": goal["status"]})
        return {"goal_id": goal_id, "status": goal["status"], "event_count": len(goal["events"]), "attempt_count": len(result["attempts"]), "human_task_count": len(result["human_tasks"])}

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
