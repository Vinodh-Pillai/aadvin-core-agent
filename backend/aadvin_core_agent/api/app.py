"""FastAPI app wiring for autonomous runtime APIs and websocket stream."""

import asyncio
import concurrent.futures
import importlib
import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aadvin_core_agent.core.config import LLMProviderConfig
from aadvin_core_agent.contracts.event_envelope import EventEnvelope
from aadvin_core_agent.dag.models import TaskDAG, TaskNode
from aadvin_core_agent.events.event_store import EventStore
from aadvin_core_agent.llm.prompts import MachineContext, build_system_prompt
from aadvin_core_agent.llm.service import LLMService
from aadvin_core_agent.orchestration.executor import default_runtime
from aadvin_core_agent.orchestration.node_runtime import NodeExecutionRuntime, create_goal_workspace
from aadvin_core_agent.persistence.database import DAGVersion, HumanTaskRecord, NodeAttemptRecord, make_session_factory
from aadvin_core_agent.persistence.factory_models import GoalRunRecord, NodeAgentRegistrationRecord, ProjectRecord
from aadvin_core_agent.personas import PersonaRegistry
from aadvin_core_agent.streaming.ws_hub import WebSocketHub


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _processing_summary(event_type: str, payload: dict[str, Any]) -> str:
    node_id = str(payload.get("node_id") or payload.get("task_id") or "").strip()
    if event_type == "NODE_ATTEMPT":
        action = payload.get("action", {})
        command = str(action.get("payload", {}).get("command", "")).strip()
        return f"Executor running {node_id or 'node'}: {command[:80]}".strip()
    if event_type == "VALIDATION_RESULT":
        return f"Validator checking {node_id or 'node'}: {payload.get('reason', payload.get('status', 'in progress'))}"
    if event_type == "DAG_UPDATED":
        return f"Planner updated DAG: {payload.get('reason', 'plan refined')}"
    if event_type == "NODE_BLOCKED":
        return f"Planner inserting prerequisite scaffold nodes: {', '.join(payload.get('blockers', [])[:2]) or 'node not ready'}"
    if event_type == "ROLLBACK_APPLIED":
        return f"Executor rollback applied: {payload.get('reason', 'retry cleanup')}"
    if event_type == "VALIDATION_RESULT" and payload.get("classification"):
        return f"Validator classified failure as {payload.get('classification')}"
    if event_type == "CONSENSUS_ATTEMPT":
        return f"Consensus evaluating {payload.get('reason', 'resolution path')}"
    if event_type == "NODE_STARTED":
        return f"Planner executing node {node_id or ''}".strip()
    if event_type == "GOAL_COMPLETED":
        return "Goal execution completed"
    if event_type == "NODE_FAILED":
        return "Node failed and requires review"
    return str(payload.get("summary", event_type))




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
        return f"curl -sS {endpoint_url.rstrip('/')}/api/chat -H 'Content-Type: application/json' -d '{json.dumps(payload)}'"
    payload = {"model": model_name, "messages": messages, "temperature": 0}
    auth = f" -H 'Authorization: Bearer {api_key}'" if api_key else ""
    return f"curl -sS {endpoint_url.rstrip('/')}/v1/chat/completions -H 'Content-Type: application/json'{auth} -d '{json.dumps(payload)}'"

def _normalize_provider_type(provider_type: str) -> str:
    normalized = provider_type.strip().lower().replace("-", "_")
    if normalized in {"openai", "openaicompatible", "openai_compatible"}:
        return "openai_compatible"
    return normalized


def _sanitize_node_title(objective: str, index: int) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", objective.lower()).strip("-")
    return cleaned[:48] or f"node-{index}"


def _infer_stage_from_objective(objective: str) -> str:
    text = objective.lower()
    if any(k in text for k in {"discover", "analyze", "inspect"}):
        return "discovery"
    if any(k in text for k in {"design", "architecture"}):
        return "design"
    if any(k in text for k in {"test", "validate"}):
        return "validation"
    if any(k in text for k in {"init", "scaffold", "setup", "install"}):
        return "scaffold"
    if any(k in text for k in {"release", "deploy"}):
        return "release"
    return "implementation"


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
            "max_retries_per_task": 30,
            "max_backtracks_per_task": 3,
        },
        "feature_flags": {
            "agentic_runtime_enabled": True,
            "contract_validation_enabled": True,
            "step_scoped_checkpointing_enabled": True,
            "human_task_actions_enabled": True,
            "live_dag_enabled": True,
            "goal_timeline_enabled": True,
        },
    }


def create_api_app() -> Any:
    fastapi = importlib.import_module("fastapi")
    pydantic = importlib.import_module("pydantic")

    FastAPI = getattr(fastapi, "FastAPI")
    HTTPException = getattr(fastapi, "HTTPException")
    WebSocket = getattr(fastapi, "WebSocket")
    Body = getattr(fastapi, "Body")
    Query = getattr(fastapi, "Query")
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

    class HumanTaskResolveRequest(BaseModel):
        type: str
        command: str | None = None
        file_path: str | None = None
        file_content: str | None = None
        input_value: str | None = None
        approve: bool | None = None

    allowed_human_actions = {
        "FIX_COMMAND",
        "APPROVE_OR_REJECT_DAG_CHANGE",
        "PROVIDE_MISSING_INPUT",
        "EDIT_ARTIFACT",
        "CHOOSE_RESOLUTION",
        "MARK_DEPENDENCY_TO_INSTALL",
        "INSERT_MANUAL_PREREQUISITE_NODE",
        "OVERRIDE_NODE_DIRECTION",
        "RESUME_WITH_FEEDBACK",
        "REVIEW_CONSENSUS_BRIEF",
        "APPROVE_SUGGESTED_FIX",
        "EDIT_AND_SUBMIT_COMMAND",
        "EDIT_AND_SUBMIT_FILE_CONTENT",
        "RETRY_NODE",
        "SKIP_NODE",
        "OVERRIDE_VALIDATOR",
        "SEND_BACK_TO_RECOVERY_AGENT",
    }

    class PersonaSaveRequest(BaseModel):
        payload: dict[str, Any]
        change_note: str = ""
        actor: str = "ui"

    class PersonaRollbackRequest(BaseModel):
        version: int
        actor: str = "ui"

    class FactoryProjectCreateRequest(BaseModel):
        name: str = Field(min_length=1)
        goal: str = Field(min_length=1)
        description: str = ""
        business_context: dict[str, Any] = Field(default_factory=dict)
        technical_preferences: dict[str, Any] = Field(default_factory=dict)
        architecture_preferences: dict[str, Any] = Field(default_factory=dict)
        deployment_preferences: dict[str, Any] = Field(default_factory=dict)
        provider_preferences: dict[str, Any] = Field(default_factory=dict)
        permission_posture: str = "autonomous"
        advanced_policy_json: dict[str, Any] = Field(default_factory=dict)

    class FactoryRunCreateRequest(BaseModel):
        user_action: str = "user_requested_run"
        root_goal_text: str | None = None

    class NodeAgentRegisterRequest(BaseModel):
        node_id: str = Field(min_length=1)
        name: str = Field(min_length=1)
        capabilities_json: dict[str, Any] = Field(default_factory=dict)
        tools_json: dict[str, Any] = Field(default_factory=dict)
        endpoint_url: str = ""
        auth_config_json: dict[str, Any] = Field(default_factory=dict)

    app = FastAPI(title="AadVin Core Agent")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    hub = WebSocketHub()
    runtime = default_runtime()
    llm_service = LLMService()
    session_factory = make_session_factory()
    event_store = EventStore(session_factory)
    persona_registry = PersonaRegistry(session_factory)
    persona_registry.ensure_defaults()
    goals: dict[str, dict[str, Any]] = {}
    db_path = Path("aadvin_core_agent.db")

    def _connect_db() -> sqlite3.Connection:
        return sqlite3.connect(db_path)

    def _init_tables() -> None:
        with _connect_db() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS app_goals (goal_id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS runtime_config (config_id INTEGER PRIMARY KEY CHECK (config_id = 1), payload_json TEXT NOT NULL, updated_at TEXT NOT NULL)")
            existing = conn.execute("SELECT payload_json FROM runtime_config WHERE config_id = 1").fetchone()
            if existing is None:
                conn.execute("INSERT INTO runtime_config (config_id, payload_json, updated_at) VALUES (1, ?, ?)", (json.dumps(_default_config_payload()), _utc_now()))

    def _load_runtime_config() -> dict[str, Any]:
        with _connect_db() as conn:
            row = conn.execute("SELECT payload_json FROM runtime_config WHERE config_id = 1").fetchone()
        return json.loads(row[0]) if row else _default_config_payload()

    def _save_runtime_config(payload: dict[str, Any]) -> dict[str, Any]:
        with _connect_db() as conn:
            conn.execute("INSERT INTO runtime_config (config_id, payload_json, updated_at) VALUES (1, ?, ?) ON CONFLICT(config_id) DO UPDATE SET payload_json=excluded.payload_json, updated_at=excluded.updated_at", (json.dumps(payload), _utc_now()))
        return payload

    def _upsert_goal(goal: dict[str, Any]) -> None:
        with _connect_db() as conn:
            conn.execute(
                "INSERT INTO app_goals (goal_id, title, description, status, created_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(goal_id) DO UPDATE SET title=excluded.title, description=excluded.description, status=excluded.status, created_at=excluded.created_at",
                (goal["goal_id"], goal["title"], goal["description"], goal["status"], goal["created_at"]),
            )

    def _delete_goal_row(goal_id: str) -> None:
        with _connect_db() as conn:
            conn.execute("DELETE FROM app_goals WHERE goal_id = ?", (goal_id,))

    def _load_goals() -> dict[str, dict[str, Any]]:
        with _connect_db() as conn:
            rows = conn.execute("SELECT goal_id, title, description, status, created_at FROM app_goals").fetchall()
        return {
            goal_id: {
                "goal_id": goal_id,
                "title": title,
                "description": description,
                "status": status,
                "created_at": created_at,
                "events": runtime.workflow_engine.replay(goal_id).get("events", []),
                "dag": None,
                "human_tasks": [],
                "processing_summary": "Awaiting execution.",
            }
            for goal_id, title, description, status, created_at in rows
        }

    _init_tables()
    goals = _load_goals()

    async def _emit(goal_id: str, event_type: str, dag_version: int, node_id: str | None, attempt_id: str | None, payload: dict[str, Any]) -> None:
        event = {
            "timestamp": _utc_now(),
            "goal_id": goal_id,
            "dag_version": dag_version,
            "node_id": node_id,
            "attempt_id": attempt_id,
            "type": event_type,
            "payload": payload,
        }
        runtime.workflow_engine.append_event(goal_id, event_type, event, task_id=node_id)
        runtime.workflow_engine.append_event(goal_id, "TIMELINE_EVENT_CREATED", {"source_event_type": event_type, "node_id": node_id, "attempt_id": attempt_id}, task_id=node_id)
        goal = goals.get(goal_id)
        if goal is not None:
            goal.setdefault("events", []).append(event)
            goal["processing_summary"] = _processing_summary(event_type, {**payload, "node_id": node_id})
            _upsert_goal(goal)
        await hub.broadcast_json(event)

    @app.get("/health")
    async def health() -> dict:
        env = runtime.env_scanner.scan()
        return {"status": "ok", "python": env.python_version}

    @app.get("/api/config")
    async def get_runtime_config() -> dict:
        return _load_runtime_config()

    @app.put("/api/config")
    async def update_runtime_config(payload: ConfigUpdateRequest = Body(...)) -> dict:
        current = _load_runtime_config()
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
                "max_retries_per_task": max(1, int(payload.execution.get("max_retries_per_task", 30))),
                "max_backtracks_per_task": max(0, int(payload.execution.get("max_backtracks_per_task", 3))),
            },
            "feature_flags": current.get("feature_flags", _default_config_payload()["feature_flags"]),
        }
        return _save_runtime_config(merged)

    @app.get("/api/goals")
    async def list_goals(q: str | None = Query(default=None)) -> dict:
        query = (q or "").strip().lower()
        items = list(goals.values())
        if query:
            items = [g for g in items if query in g["title"].lower() or query in g["description"].lower() or query in g["goal_id"].lower()]
        return {
            "goals": [
                {
                    "goal_id": g["goal_id"],
                    "title": g["title"],
                    "description": g["description"],
                    "status": g["status"],
                    "created_at": g["created_at"],
                    "processing_summary": g.get("processing_summary", "Awaiting execution."),
                }
                for g in items
            ]
        }

    @app.post("/api/goals")
    async def create_goal(payload: GoalCreateRequest = Body(...)) -> dict:
        goal_id = f"goal-{uuid.uuid4().hex[:8]}"
        goal = {"goal_id": goal_id, "title": payload.title, "description": payload.description, "status": "queued", "created_at": _utc_now(), "events": [], "dag": None, "human_tasks": [], "processing_summary": "Goal created and queued."}
        goals[goal_id] = goal
        _upsert_goal(goal)
        await _emit(goal_id, "GOAL_CREATED", 0, None, None, {"title": payload.title, "description": payload.description})
        return goal

    @app.delete("/api/goals/{goal_id}")
    async def delete_goal(goal_id: str) -> dict:
        if goal_id not in goals:
            raise HTTPException(status_code=404, detail="Goal not found")
        goals.pop(goal_id, None)
        _delete_goal_row(goal_id)
        await hub.broadcast_json({"type": "GOAL_DELETED", "goal_id": goal_id, "timestamp": _utc_now()})
        return {"status": "deleted", "goal_id": goal_id}

    @app.get("/api/goals/{goal_id}")
    async def get_goal(goal_id: str) -> dict:
        goal = goals.get(goal_id)
        if not goal:
            raise HTTPException(status_code=404, detail="Goal not found")
        return goal

    @app.get("/api/personas")
    async def list_personas(q: str | None = Query(default=None)) -> dict:
        return {"personas": persona_registry.list_personas(query=q or "")}

    @app.get("/api/personas/{agent_id}")
    async def get_persona(agent_id: str) -> dict:
        persona = persona_registry.get_persona(agent_id)
        if persona is None:
            raise HTTPException(status_code=404, detail="Persona not found")
        return {"persona": persona}

    @app.post("/api/personas/{agent_id}/versions")
    async def save_persona_version(agent_id: str, body: PersonaSaveRequest = Body(...)) -> dict:
        payload = dict(body.payload)
        payload["agent_id"] = agent_id
        result = persona_registry.save_new_version(agent_id, payload, actor=body.actor, change_note=body.change_note)
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=result.get("errors", ["invalid persona payload"]))
        await hub.broadcast_json({
            "type": "PERSONA_UPDATED",
            "timestamp": _utc_now(),
            "agent_id": agent_id,
            "payload": {"version": result["version"], "is_active": result["is_active"]},
        })
        return result

    @app.post("/api/personas/{agent_id}/rollback")
    async def rollback_persona(agent_id: str, body: PersonaRollbackRequest = Body(...)) -> dict:
        result = persona_registry.rollback(agent_id, int(body.version), actor=body.actor)
        if not result.get("ok"):
            raise HTTPException(status_code=404, detail=result.get("error", "persona version not found"))
        await hub.broadcast_json({
            "type": "PERSONA_UPDATED",
            "timestamp": _utc_now(),
            "agent_id": agent_id,
            "payload": {"active_version": result["active_version"], "action": "rollback"},
        })
        return result

    @app.get("/api/goals/{goal_id}/details")
    async def get_goal_details(goal_id: str) -> dict:
        goal = goals.get(goal_id)
        if not goal:
            raise HTTPException(status_code=404, detail="Goal not found")

        planning = create_goal_workspace(goal_id)
        llm_logs_path = planning.planning_repo / "llm" / "requests_responses.jsonl"
        node_iterations_dir = planning.planning_repo / "node_iterations"
        evo_log_path = planning.planning_repo / "evolution_log.jsonl"
        llm_logs = [json.loads(line) for line in llm_logs_path.read_text(encoding="utf-8").splitlines() if line.strip()] if llm_logs_path.exists() else []
        evolution = [json.loads(line) for line in evo_log_path.read_text(encoding="utf-8").splitlines() if line.strip()] if evo_log_path.exists() else []
        node_iterations: dict[str, list[dict[str, Any]]] = {}
        if node_iterations_dir.exists():
            for file in sorted(node_iterations_dir.glob("*.jsonl")):
                node_iterations[file.stem] = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]

        def _git_log(repo_path: Path) -> list[dict[str, str]]:
            proc = os.popen(f"cd {repo_path} && git log --pretty=format:'%h|%ad|%s' --date=iso 2>/dev/null")
            raw = proc.read().strip()
            proc.close()
            rows = []
            for line in raw.splitlines():
                parts = line.split("|", 2)
                if len(parts) == 3:
                    rows.append({"hash": parts[0], "timestamp": parts[1], "message": parts[2]})
            return rows

        return {
            "goal": goal,
            "events": goal.get("events", []),
            "timeline": (await get_goal_timeline(goal_id)).get("timeline", []),
            "llm_logs": llm_logs,
            "node_iterations": node_iterations,
            "dag_evolution_log": evolution,
            "planning_git_timeline": _git_log(planning.planning_repo),
            "code_git_timeline": _git_log(planning.code_repo),
        }

    @app.get("/api/goals/{goal_id}/events")
    async def get_goal_events(goal_id: str) -> dict:
        goal = goals.get(goal_id)
        if not goal:
            raise HTTPException(status_code=404, detail="Goal not found")
        return {"goal_id": goal_id, "events": goal.get("events", [])}

    @app.get("/api/goals/{goal_id}/timeline")
    async def get_goal_timeline(goal_id: str) -> dict:
        if goal_id not in goals:
            raise HTTPException(status_code=404, detail="Goal not found")
        rows = runtime.workflow_engine.replay(goal_id).get("events", [])
        timeline: list[dict[str, Any]] = []
        for row in rows:
            payload = row.get("payload_json", {}) if isinstance(row, dict) else {}
            timeline.append(
                {
                    "timestamp": row.get("timestamp"),
                    "goal_id": goal_id,
                    "node_id": row.get("task_id"),
                    "source_type": "agent" if row.get("agent_id") else "orchestrator",
                    "source_id": row.get("agent_id") or "runtime",
                    "event_type": row.get("event_type"),
                    "summary": _processing_summary(str(row.get("event_type")), payload if isinstance(payload, dict) else {}),
                    "payload": payload if isinstance(payload, dict) else {},
                    "related_artifacts": payload.get("related_artifacts", []) if isinstance(payload, dict) else [],
                    "checkpoint_id": (payload.get("checkpoint", {}) or {}).get("name") if isinstance(payload, dict) else None,
                    "attempt_id": row.get("task_id"),
                }
            )
        timeline.sort(key=lambda item: item.get("timestamp", ""))
        return {"goal_id": goal_id, "timeline": timeline}

    @app.post("/api/goals/{goal_id}/human-tasks/{task_id}/resolve")
    async def resolve_human_task(goal_id: str, task_id: str, payload: HumanTaskResolveRequest = Body(...)) -> dict:
        goal = goals.get(goal_id)
        if not goal:
            raise HTTPException(status_code=404, detail="Goal not found")
        payload_data = payload.model_dump() if hasattr(payload, "model_dump") else dict(vars(payload))
        action_type = str(payload_data.get("type", "")).strip()
        if action_type not in allowed_human_actions:
            raise HTTPException(status_code=400, detail=f"Unsupported human task action '{action_type}'")
        tasks = goal.get("human_tasks", [])
        target = next((t for t in tasks if t.get("id") == task_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Human task not found")
        await _emit(goal_id, "HUMAN_TASK_ACTION_SUBMITTED", int(goal.get("dag", {}).get("version", 1) if goal.get("dag") else 1), target.get("node_id"), None, {"task_id": task_id, "action": action_type})
        target["status"] = "resolved"
        target["user_response"] = payload_data
        target["updated_at"] = _utc_now()
        target["resolved_by"] = "human"
        target["steering"] = {
            "action": action_type,
            "command_override": payload_data.get("command"),
            "artifact_edit": {"path": payload_data.get("file_path"), "content": payload_data.get("file_content")} if payload_data.get("file_path") else None,
            "input": payload_data.get("input_value"),
            "approve": payload_data.get("approve"),
        }
        await _emit(goal_id, "HUMAN_TASK_RESOLVED", int(goal.get("dag", {}).get("version", 1) if goal.get("dag") else 1), target.get("node_id"), None, {"task_id": task_id, "resolution": payload_data})
        goal["status"] = "in_progress"
        _upsert_goal(goal)
        return {"status": "accepted", "task_id": task_id, "goal_id": goal_id}

    @app.post("/api/goals/{goal_id}/run")
    async def run_goal(goal_id: str, payload: RunGoalRequest = Body(...)) -> dict:
        goal = goals.get(goal_id)
        if not goal:
            raise HTTPException(status_code=404, detail="Goal not found")

        runtime_cfg = _load_runtime_config()
        persona_bindings = {item["agent_id"]: item["version"] for item in persona_registry.list_personas()}
        llm_config = LLMProviderConfig(
            provider_type=_normalize_provider_type(payload.provider_type or runtime_cfg["llm"]["provider_type"]),
            endpoint_url=payload.endpoint_url or runtime_cfg["llm"]["endpoint_url"],
            model_name=payload.model_name or runtime_cfg["llm"]["model_name"],
            api_key=payload.api_key if payload.api_key is not None else runtime_cfg["llm"].get("api_key"),
            timeout=max(5, payload.timeout) if payload.timeout is not None else int(runtime_cfg["llm"]["timeout"]),
            retry_count=payload.retry_count if payload.retry_count is not None else int(runtime_cfg["llm"]["retry_count"]),
        )

        goal["status"] = "in_progress"
        goal["persona_bindings"] = persona_bindings
        _upsert_goal(goal)
        planning = create_goal_workspace(goal_id)

        machine = MachineContext(
            os=("windows" if os.name == "nt" else "linux"),
            shell=("powershell" if os.name == "nt" else "bash"),
            workspace=str(planning.code_repo),
            tools={"python": runtime.env_scanner.scan().python_version, "node": runtime.env_scanner.scan().has_node, "git": runtime.env_scanner.scan().has_git},
        )

        def _call_llm_blocking(messages: list[dict[str, str]], task_type: str) -> dict[str, Any]:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(lambda: asyncio.run(llm_service.run_json(messages=messages, config=llm_config, task_type=task_type)))
                try:
                    return future.result(timeout=max(10, llm_config.timeout + 5))
                except Exception:
                    return {"parsed": None}

        # Multi-turn planning bootstrap.
        planner_messages = [
            {"role": "system", "content": build_system_prompt("dag_planner", machine)},
            {"role": "user", "content": payload.goal_prompt},
            {"role": "user", "content": "Refine into executable nodes with dependencies and retry budgets."},
        ]
        try:
            planner_round_1 = await llm_service.run_json(messages=planner_messages[:2], config=llm_config, task_type="dag_planner")
            planner_round_2 = await llm_service.run_json(messages=planner_messages, config=llm_config, task_type="dag_planner")
            parsed = planner_round_2.get("parsed") or planner_round_1.get("parsed") or {}
        except Exception as exc:
            planner_round_1 = {"parsed": None, "error": str(exc)}
            planner_round_2 = {"parsed": None, "error": str(exc)}
            parsed = {}
        raw_nodes = parsed.get("nodes") if isinstance(parsed, dict) else None
        if not isinstance(raw_nodes, list) or not raw_nodes:
            raw_nodes = [
                {"node_id": "initialize-project", "objective": "Initialize project workspace", "validation_strategy": "command_success", "dependencies": [], "input": {"command": "pwd"}},
                {"node_id": "install-dependencies", "objective": "Install required dependencies", "validation_strategy": "command_success", "dependencies": ["initialize-project"], "input": {"command": "python -m pip --version"}},
                {"node_id": "implement-solution", "objective": "Implement requested workflow components", "validation_strategy": "command_success", "dependencies": ["install-dependencies"], "input": {"command": "ls"}},
                {"node_id": "verify-solution", "objective": "Run verification checks", "validation_strategy": "command_success", "dependencies": ["implement-solution"], "input": {"command": "pytest -q"}},
            ]

        tasks: list[TaskNode] = []
        for i, item in enumerate(raw_nodes, start=1):
            objective = str(item.get("objective", payload.goal_prompt))
            node_id = str(item.get("node_id", _sanitize_node_title(objective, i)))
            validator = str(item.get("validation_strategy", item.get("validator", "command_success")))
            description = str(item.get("input", {}).get("command", objective))
            stage = str(item.get("stage", _infer_stage_from_objective(objective)))
            preconditions = item.get("preconditions", {})
            if not isinstance(preconditions, dict):
                preconditions = {}
            if stage not in {"discovery", "design"}:
                preconditions.setdefault("required_environment", ["workspace_exists"])
            if "src" in description:
                preconditions.setdefault("required_directories", ["src"])
            tasks.append(
                TaskNode(
                    task_id=node_id,
                    title=validator,
                    description=description,
                    depends_on=[str(x) for x in item.get("dependencies", item.get("depends_on", []))],
                    stage=stage,
                    preconditions=preconditions,
                    contract={
                        "title": objective,
                        "purpose": f"Execute operational step for {node_id}",
                        "owner_agent": str(item.get("owner_agent", "executor")),
                        "inputs": [description],
                        "expected_outputs": [str(v) for v in item.get("expected_outputs", []) if str(v).strip()],
                        "validation_contract": {"validator": validator},
                        "recovery_policy": {"retryable": True},
                        "success_criteria": [str(v) for v in item.get("success_criteria", []) if str(v).strip()],
                    },
                )
            )

        dag = TaskDAG(goal_id=goal_id, tasks=tasks)
        planning.write_dag_version(1, dag, "initial multi-turn DAG")
        planning.append_llm_exchange("dag_planner", {"round_1": planner_round_1, "round_2": planner_round_2})
        planning.commit_planning("dag-v1: initial multi-turn DAG")

        await _emit(goal_id, "DAG_UPDATED", 1, None, None, {"version": 1, "reason": "initial multi-turn DAG", "dag": dag.model_dump(mode="json")})

        def node_planner(node: TaskNode, history: list[Any], last: dict[str, Any] | None) -> dict[str, Any]:
            runtime_state = (
                "Workspace execution summary:\n"
                f"- what already succeeded: {[h.node_id for h in history if getattr(h.validator, 'status', '') == 'success'][:5]}\n"
                f"- what currently exists in workspace: {sorted([p.name for p in planning.code_repo.iterdir()]) if planning.code_repo.exists() else []}\n"
                f"- what failed most recently: {(last or {}).get('action', {}).get('payload', {}).get('command', 'none') if isinstance(last, dict) else 'none'}\n"
                f"- why it failed: {(last or {}).get('validator', {}).get('reason', 'n/a') if isinstance(last, dict) else 'n/a'}\n"
                "- what should not be repeated: do not recreate existing directories; avoid duplicate commands\n"
                f"- the exact next objective: {node.description}"
            )
            failure_suffix = (
                "\nYour previous command was invalid or failed.\n"
                "You MUST generate a corrected executable command.\n"
                "DO NOT repeat previous response.\n"
                f"Error Context JSON: {json.dumps(last, default=str)}"
            ) if last else ""
            prompt = (
                f"Node objective: {node.task_id}\n"
                f"Execution target: {node.description}\n"
                f"Attempt history length: {len(history)}"
                f"\n{runtime_state}\n"
                f"{failure_suffix}"
            )
            messages = [
                {"role": "system", "content": build_system_prompt("node_executor", machine)},
                {"role": "user", "content": prompt},
            ]
            response = _call_llm_blocking(messages, "node_executor")
            parsed = response.get("parsed") or {}
            command = str(parsed.get("command", node.description)).strip()
            return {"type": "run_command", "payload": {"command": command}}

        def replanner(failure_payload: dict[str, Any]) -> dict[str, Any]:
            messages = [
                {"role": "system", "content": "Your previous command was invalid or failed. You MUST generate a corrected executable command. DO NOT repeat previous response. Return STRICT JSON only."},
                {"role": "user", "content": json.dumps(failure_payload)},
            ]
            response = _call_llm_blocking(messages, "node_executor")
            parsed = response.get("parsed") or {}
            cmd = str(parsed.get("command", "")).strip()
            if cmd:
                return {"decision": "retry_same_node", "action": {"type": "run_command", "payload": {"command": cmd}}}
            return {"decision": "retry_same_node"}

        def emit_runtime(event_type: str, body: dict[str, Any]) -> None:
            asyncio.create_task(_emit(goal_id, event_type, int(body.get("dag_version", 1)), body.get("node_id"), body.get("attempt_id"), body.get("payload", {})))

        runtime_loop = NodeExecutionRuntime(
            goal_id=goal_id,
            dag=dag,
            workspace=planning.code_repo,
            planning_manager=planning,
            max_attempts_per_node=max(1, payload.max_retries_per_task or runtime_cfg["execution"]["max_retries_per_task"]),
            dag_version=1,
            event_callback=emit_runtime,
            node_planner=node_planner,
            failure_replanner=replanner,
        )
        result = runtime_loop.run_ready_nodes()

        with session_factory() as session:
            session.add(DAGVersion(goal_id=goal_id, version=result["dag_version"], reason="runtime result", dag_json=result["dag"]))
            for attempt in result["attempts"]:
                session.add(NodeAttemptRecord(goal_id=goal_id, node_id=attempt["node_id"], attempt_number=attempt["attempt"], action_json=attempt["action"], result_json=attempt["result"], validator_json=attempt["validator"]))
            for human in result["human_tasks"]:
                session.add(
                    HumanTaskRecord(
                        goal_id=goal_id,
                        node_id=human["node_id"],
                        task_id=human.get("task_id") or human.get("id"),
                        issue_type=human.get("issue_type"),
                        summary=human.get("summary"),
                        reason=human["reason"],
                        current_action=human.get("current_action"),
                        suggested_resolutions=human.get("suggested_resolutions"),
                        editable_fields=human.get("editable_fields"),
                        status=human["status"],
                    )
                )
            session.commit()

        goal["dag"] = result["dag"]
        goal["human_tasks"] = result["human_tasks"]
        goal["workspace_state"] = result.get("workspace_state", {})
        goal["durable_workspace_state"] = result.get("durable_workspace_state", {})
        goal["checkpoint"] = result.get("checkpoint")
        goal["rollbacks"] = result.get("rollbacks", [])
        goal["checkpoint_summaries"] = result.get("checkpoint_summaries", [])
        goal["agents"] = result.get("agents", [])
        goal["status"] = "paused-human-review" if result["human_tasks"] else "completed"
        _upsert_goal(goal)

        await _emit(goal_id, "GOAL_COMPLETED" if goal["status"] == "completed" else "NODE_FAILED", result["dag_version"], None, None, {"status": goal["status"]})
        return {"goal_id": goal_id, "status": goal["status"], "attempt_count": len(result["attempts"]), "human_task_count": len(result["human_tasks"]), "dag_version": result["dag_version"]}

    @app.get("/api/factory/projects")
    async def list_factory_projects() -> dict:
        with session_factory() as session:
            rows = session.query(ProjectRecord).order_by(ProjectRecord.created_at.desc()).all()
            return {
                "projects": [
                    {
                        "id": row.id,
                        "name": row.name,
                        "goal": row.goal,
                        "description": row.description,
                        "status": row.status,
                        "permission_posture": (row.business_context or {}).get("permission_posture", "autonomous"),
                        "created_at": row.created_at.isoformat() if row.created_at else None,
                    }
                    for row in rows
                ]
            }

    @app.post("/api/factory/projects")
    async def create_factory_project(payload: FactoryProjectCreateRequest = Body(...)) -> dict:
        project_id = f"proj-{uuid.uuid4().hex[:10]}"
        with session_factory() as session:
            session.add(
                ProjectRecord(
                    id=project_id,
                    name=payload.name,
                    goal=payload.goal,
                    description=payload.description,
                    business_context={**payload.business_context, "permission_posture": payload.permission_posture},
                    technical_preferences=payload.technical_preferences,
                    architecture_preferences=payload.architecture_preferences,
                    deployment_preferences=payload.deployment_preferences,
                    approval_policy_id=payload.permission_posture,
                    provider_policy_id=json.dumps(payload.provider_preferences),
                    workspace_id=f"ws-{project_id}",
                    status="active",
                )
            )
            session.commit()
        event_store.append(EventEnvelope(source="api.factory", event_type="project.created", project_id=project_id, payload={"name": payload.name, "permission_posture": payload.permission_posture, "advanced_policy": payload.advanced_policy_json}))
        return {"project_id": project_id, "status": "created"}

    @app.post("/api/factory/projects/{project_id}/runs")
    async def create_factory_run(project_id: str, payload: FactoryRunCreateRequest = Body(...)) -> dict:
        run_id = f"run-{uuid.uuid4().hex[:10]}"
        with session_factory() as session:
            project = session.get(ProjectRecord, project_id)
            if project is None:
                raise HTTPException(status_code=404, detail="Project not found")
            session.add(
                GoalRunRecord(
                    id=run_id,
                    project_id=project_id,
                    root_goal_text=payload.root_goal_text or project.goal,
                    triggering_user_action=payload.user_action,
                    status="created",
                    current_phase="planning",
                )
            )
            session.commit()
        event_store.append(EventEnvelope(source="api.factory", event_type="run.created", project_id=project_id, run_id=run_id, payload={"user_action": payload.user_action}))
        return {"project_id": project_id, "run_id": run_id, "status": "created"}

    @app.get("/api/factory/events")
    async def query_factory_events(project_id: str | None = Query(default=None), run_id: str | None = Query(default=None), cursor: str | None = Query(default=None), limit: int = Query(default=200)) -> dict:
        return {"events": event_store.query(project_id=project_id, run_id=run_id, cursor=cursor, limit=limit)}

    @app.get("/api/factory/events/stream")
    async def stream_factory_events(project_id: str | None = Query(default=None), run_id: str | None = Query(default=None), cursor: str | None = Query(default=None)):
        StreamingResponse = getattr(importlib.import_module("fastapi.responses"), "StreamingResponse")

        async def _gen():
            for item in event_store.query(project_id=project_id, run_id=run_id, cursor=cursor, limit=500):
                yield f"data: {json.dumps(item)}\n\n"
            async for evt in event_store.subscribe():
                if project_id and evt.get("project_id") != project_id:
                    continue
                if run_id and evt.get("run_id") != run_id:
                    continue
                yield f"data: {json.dumps(evt)}\n\n"

        return StreamingResponse(_gen(), media_type="text/event-stream")

    @app.post("/api/factory/node-agents/register")
    async def register_node_agent(payload: NodeAgentRegisterRequest = Body(...)) -> dict:
        with session_factory() as session:
            existing = session.get(NodeAgentRegistrationRecord, payload.node_id)
            if existing is None:
                existing = NodeAgentRegistrationRecord(node_id=payload.node_id, name=payload.name)
                session.add(existing)
            existing.name = payload.name
            existing.capabilities_json = payload.capabilities_json
            existing.tools_json = payload.tools_json
            existing.endpoint_url = payload.endpoint_url
            existing.auth_config_json = payload.auth_config_json
            existing.status = "online"
            existing.last_heartbeat = datetime.utcnow()
            session.commit()
        event_store.append(EventEnvelope(source="api.factory.node_agent", event_type="node_agent.registered", payload={"node_id": payload.node_id, "name": payload.name}))
        return {"status": "registered", "node_id": payload.node_id}

    @app.post("/api/factory/node-agents/{node_id}/heartbeat")
    async def heartbeat_node_agent(node_id: str) -> dict:
        with session_factory() as session:
            agent = session.get(NodeAgentRegistrationRecord, node_id)
            if agent is None:
                raise HTTPException(status_code=404, detail="Node agent not found")
            agent.last_heartbeat = datetime.utcnow()
            agent.status = "online"
            session.commit()
        event_store.append(EventEnvelope(source="api.factory.node_agent", event_type="node_agent.heartbeat", payload={"node_id": node_id}))
        return {"status": "ok", "node_id": node_id}

    @app.get("/api/factory/node-agents")
    async def list_node_agents() -> dict:
        with session_factory() as session:
            rows = session.query(NodeAgentRegistrationRecord).order_by(NodeAgentRegistrationRecord.name.asc()).all()
        return {
            "node_agents": [
                {
                    "node_id": row.node_id,
                    "name": row.name,
                    "status": row.status,
                    "last_heartbeat": row.last_heartbeat.isoformat() if row.last_heartbeat else None,
                    "endpoint_url": row.endpoint_url,
                }
                for row in rows
            ]
        }

    @app.websocket("/ws/logs")
    async def ws_logs(websocket: WebSocket):
        await hub.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        finally:
            hub.disconnect(websocket)

    @app.websocket("/ws/factory/events")
    async def ws_factory_events(websocket: WebSocket):
        await websocket.accept()
        try:
            async for event in event_store.subscribe():
                await websocket.send_json(event)
        finally:
            await websocket.close()

    return app
