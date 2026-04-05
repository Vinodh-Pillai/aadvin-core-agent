"""Factory-only FastAPI app for AadVin control plane."""

from __future__ import annotations

import asyncio
import importlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from aadvin_core_agent.contracts.event_envelope import EventEnvelope
from aadvin_core_agent.events.event_store import EventStore
from aadvin_core_agent.persistence.database import make_session_factory
from aadvin_core_agent.persistence.factory_models import (
    FactoryEventRecord,
    GoalRunRecord,
    NodeAgentRegistrationRecord,
    PermissionRequestRecord,
    ProjectRecord,
)


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def create_api_app() -> Any:
    fastapi = importlib.import_module("fastapi")
    pydantic = importlib.import_module("pydantic")

    FastAPI = getattr(fastapi, "FastAPI")
    HTTPException = getattr(fastapi, "HTTPException")
    WebSocket = getattr(fastapi, "WebSocket")
    Query = getattr(fastapi, "Query")
    CORSMiddleware = getattr(importlib.import_module("fastapi.middleware.cors"), "CORSMiddleware")
    BaseModel = getattr(pydantic, "BaseModel")
    Field = getattr(pydantic, "Field")

    class FactoryProjectCreateRequest(BaseModel):
        name: str = Field(min_length=1)
        goal: str = Field(min_length=1)
        description: str = ""
        business_context: dict[str, Any] = Field(default_factory=dict)
        technical_preferences: dict[str, Any] = Field(default_factory=dict)
        architecture_preferences: dict[str, Any] = Field(default_factory=dict)
        deployment_preferences: dict[str, Any] = Field(default_factory=dict)
        provider_preferences: dict[str, Any] = Field(default_factory=dict)
        permission_posture: Literal["autonomous", "balanced", "restricted"] = "autonomous"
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

    class PermissionResolveRequest(BaseModel):
        resolution: str = Field(pattern="^(approve_once|approve_session|approve_run|approve_project|deny)$")
        actor: str = "ui"
        note: str = ""

    app = FastAPI(title="AadVin Factory API")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

    session_factory = make_session_factory()
    event_store = EventStore(session_factory)
    subscribers: set[WebSocket] = set()

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/factory/projects")
    async def factory_list_projects() -> dict[str, Any]:
        with session_factory() as db:
            projects = db.query(ProjectRecord).order_by(ProjectRecord.created_at.desc()).all()
            return {
                "projects": [
                    {
                        "id": p.id,
                        "name": p.name,
                        "goal": p.goal,
                        "description": p.description,
                        "status": p.status,
                        "permission_posture": p.business_context.get("permission_posture", "autonomous"),
                    }
                    for p in projects
                ]
            }

    @app.post("/api/factory/projects")
    async def factory_create_project(payload: FactoryProjectCreateRequest) -> dict[str, Any]:
        project_id = f"proj-{uuid.uuid4().hex[:10]}"
        description = getattr(payload, "description", "") or ""
        permission_posture = getattr(payload, "permission_posture", "autonomous") or "autonomous"
        business_context = dict(getattr(payload, "business_context", {}) or {})
        technical_preferences = dict(getattr(payload, "technical_preferences", {}) or {})
        architecture_preferences = dict(getattr(payload, "architecture_preferences", {}) or {})
        deployment_preferences = dict(getattr(payload, "deployment_preferences", {}) or {})
        provider_preferences = dict(getattr(payload, "provider_preferences", {}) or {})
        advanced_policy_json = dict(getattr(payload, "advanced_policy_json", {}) or {})

        business_context["permission_posture"] = permission_posture
        business_context["provider_preferences"] = provider_preferences
        business_context["advanced_policy_json"] = advanced_policy_json

        with session_factory() as db:
            record = ProjectRecord(
                id=project_id,
                name=payload.name,
                goal=payload.goal,
                description=description,
                business_context=business_context,
                technical_preferences=technical_preferences,
                architecture_preferences=architecture_preferences,
                deployment_preferences=deployment_preferences,
                status="active",
            )
            db.add(record)
            db.add(
                FactoryEventRecord(
                    project_id=project_id,
                    goal_run_id="",
                    task_id=None,
                    event_type="project.created",
                    payload_json={"name": payload.name, "permission_posture": permission_posture},
                )
            )
            db.commit()
        event_store.append(EventEnvelope(source="factory.api", event_type="project.created", project_id=project_id, payload={"name": payload.name}))
        return {"project_id": project_id}

    @app.post("/api/factory/projects/{project_id}/runs")
    async def factory_create_run(project_id: str, payload: FactoryRunCreateRequest) -> dict[str, Any]:
        run_id = f"run-{uuid.uuid4().hex[:10]}"
        with session_factory() as db:
            project = db.get(ProjectRecord, project_id)
            if project is None:
                raise HTTPException(status_code=404, detail="project not found")
            run = GoalRunRecord(
                id=run_id,
                project_id=project_id,
                root_goal_text=payload.root_goal_text or project.goal,
                triggering_user_action=payload.user_action,
                status="created",
                current_phase="planning",
                started_at=_utc_now(),
            )
            db.add(run)
            db.add(FactoryEventRecord(project_id=project_id, goal_run_id=run_id, task_id=None, event_type="run.created", payload_json={"root_goal_text": run.root_goal_text}))
            db.commit()
        event_store.append(EventEnvelope(source="factory.api", event_type="run.created", project_id=project_id, run_id=run_id, payload={"root_goal_text": payload.root_goal_text or ""}))
        return {"run_id": run_id, "status": "created", "current_phase": "planning"}

    @app.get("/api/factory/events")
    async def factory_events(project_id: str | None = None, run_id: str | None = None, cursor: str | None = None, limit: int = Query(200, ge=1, le=1000)) -> dict[str, Any]:
        return {"events": event_store.query(project_id=project_id, run_id=run_id, cursor=cursor, limit=limit)}

    @app.get("/api/factory/events/stream")
    async def factory_events_stream(project_id: str | None = None, run_id: str | None = None):
        StreamingResponse = getattr(importlib.import_module("fastapi.responses"), "StreamingResponse")

        async def _iter():
            async for event in event_store.subscribe():
                if project_id and event.get("project_id") != project_id:
                    continue
                if run_id and event.get("run_id") != run_id:
                    continue
                yield f"event: {event['event_type']}\ndata: {json.dumps(event)}\n\n"

        return StreamingResponse(_iter(), media_type="text/event-stream")

    @app.get("/api/factory/permission-requests")
    async def list_permission_requests(project_id: str, status: str = "open") -> dict[str, Any]:
        with session_factory() as db:
            rows = (
                db.query(PermissionRequestRecord)
                .filter(PermissionRequestRecord.project_id == project_id, PermissionRequestRecord.status == status)
                .order_by(PermissionRequestRecord.created_at.asc())
                .all()
            )
            return {
                "permission_requests": [
                    {
                        "id": r.id,
                        "project_id": r.project_id,
                        "run_id": r.goal_run_id,
                        "task_id": r.task_id,
                        "request_type": r.request_type,
                        "reason": r.reason,
                        "options": r.options_json or {},
                        "status": r.status,
                    }
                    for r in rows
                ]
            }

    @app.post("/api/factory/permission-requests/{request_id}/resolve")
    async def resolve_permission_request(request_id: str, payload: PermissionResolveRequest) -> dict[str, Any]:
        with session_factory() as db:
            req = db.get(PermissionRequestRecord, request_id)
            if req is None:
                raise HTTPException(status_code=404, detail="permission request not found")
            req.status = "resolved" if payload.resolution != "deny" else "denied"
            req.resolved_by = payload.actor
            req.resolved_at = _utc_now()
            req.resolution_payload_json = {"resolution": payload.resolution, "note": payload.note}
            db.commit()
            event_store.append(
                EventEnvelope(
                    source="factory.permissions",
                    event_type="permission.resolved",
                    project_id=req.project_id,
                    run_id=req.goal_run_id,
                    task_id=req.task_id,
                    payload={"request_id": request_id, "resolution": payload.resolution, "scope": payload.resolution},
                )
            )
            return {"id": request_id, "status": req.status}

    @app.post("/api/factory/node-agents/register")
    async def register_node_agent(payload: NodeAgentRegisterRequest) -> dict[str, Any]:
        with session_factory() as db:
            row = db.get(NodeAgentRegistrationRecord, payload.node_id)
            if row is None:
                row = NodeAgentRegistrationRecord(
                    node_id=payload.node_id,
                    name=payload.name,
                    capabilities_json=payload.capabilities_json,
                    tools_json=payload.tools_json,
                    endpoint_url=payload.endpoint_url,
                    auth_config_json=payload.auth_config_json,
                    status="online",
                    last_heartbeat=_utc_now(),
                )
                db.add(row)
            else:
                row.name = payload.name
                row.capabilities_json = payload.capabilities_json
                row.tools_json = payload.tools_json
                row.endpoint_url = payload.endpoint_url
                row.auth_config_json = payload.auth_config_json
                row.status = "online"
                row.last_heartbeat = _utc_now()
            db.commit()
        return {"node_id": payload.node_id, "status": "registered"}

    @app.post("/api/factory/node-agents/{node_id}/heartbeat")
    async def node_agent_heartbeat(node_id: str) -> dict[str, Any]:
        with session_factory() as db:
            row = db.get(NodeAgentRegistrationRecord, node_id)
            if row is None:
                raise HTTPException(status_code=404, detail="node agent not found")
            row.last_heartbeat = _utc_now()
            row.status = "online"
            db.commit()
        return {"node_id": node_id, "status": "ok"}

    @app.get("/api/factory/node-agents")
    async def list_node_agents() -> dict[str, Any]:
        with session_factory() as db:
            rows = db.query(NodeAgentRegistrationRecord).order_by(NodeAgentRegistrationRecord.node_id.asc()).all()
            agents = [{"node_id": r.node_id, "name": r.name, "status": r.status, "last_heartbeat": r.last_heartbeat.isoformat() if r.last_heartbeat else None} for r in rows]
            return {"agents": agents, "node_agents": agents}

    @app.websocket("/ws/factory/events")
    async def ws_factory_events(websocket: WebSocket):
        await websocket.accept()
        subscribers.add(websocket)
        try:
            while True:
                await asyncio.sleep(20)
                await websocket.send_json({"type": "heartbeat", "ts": _utc_now().isoformat()})
        finally:
            subscribers.discard(websocket)

    async def _fanout_events() -> None:
        async for event in event_store.subscribe():
            dead: list[WebSocket] = []
            for ws in subscribers:
                try:
                    await ws.send_json(event)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                subscribers.discard(ws)

    @app.on_event("startup")
    async def startup_event() -> None:
        app.state.fanout_task = asyncio.create_task(_fanout_events())

    @app.on_event("shutdown")
    async def shutdown_event() -> None:
        task = getattr(app.state, "fanout_task", None)
        if task is not None:
            task.cancel()

    return app
