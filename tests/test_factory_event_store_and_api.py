import asyncio
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

from aadvin_core_agent.api.app import create_api_app
from aadvin_core_agent.persistence.database import make_session_factory
from aadvin_core_agent.persistence.factory_models import ProjectRecord


def _route(app, path: str, method: str):
    for route in app.routes:
        if getattr(route, "path", None) == path and method.upper() in getattr(route, "methods", set()):
            return route.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def test_factory_project_run_and_events():
    with tempfile.TemporaryDirectory() as td:
        prev = Path.cwd()
        os.chdir(td)
        try:
            app = create_api_app()
            create_project = _route(app, "/api/factory/projects", "POST")
            create_run = _route(app, "/api/factory/projects/{project_id}/runs", "POST")
            query_events = _route(app, "/api/factory/events", "GET")

            project = asyncio.run(
                create_project(
                    SimpleNamespace(
                        name="Factory migration",
                        goal="Ship factory runtime",
                        description="move to factory-only path",
                        business_context={"team": "core"},
                        technical_preferences={"backend": "fastapi"},
                        architecture_preferences={"orchestrator": "v2"},
                        deployment_preferences={"target": "local"},
                        provider_preferences={"llm": "mock"},
                        permission_posture="autonomous",
                        advanced_policy_json={"max_auto_delete_file_count": 25},
                    )
                )
            )
            run = asyncio.run(create_run(project["project_id"], SimpleNamespace(user_action="start_run", root_goal_text=None)))

            assert run["status"] == "created"
            run_events = asyncio.run(query_events(project["project_id"], run["run_id"], None, 100))
            run_event_types = [evt["event_type"] for evt in run_events["events"]]
            assert "run.created" in run_event_types
            project_events = asyncio.run(query_events(project["project_id"], None, None, 100))
            project_event_types = [evt["event_type"] for evt in project_events["events"]]
            assert "project.created" in project_event_types
        finally:
            os.chdir(prev)


def test_node_agent_register_and_heartbeat():
    with tempfile.TemporaryDirectory() as td:
        prev = Path.cwd()
        os.chdir(td)
        try:
            app = create_api_app()
            register = _route(app, "/api/factory/node-agents/register", "POST")
            heartbeat = _route(app, "/api/factory/node-agents/{node_id}/heartbeat", "POST")
            list_agents = _route(app, "/api/factory/node-agents", "GET")

            payload = SimpleNamespace(
                node_id="node-1",
                name="Local Worker",
                capabilities_json={"langs": ["py"]},
                tools_json={"shell": True},
                endpoint_url="http://localhost:9999",
                auth_config_json={"mode": "none"},
            )
            result = asyncio.run(register(payload))
            assert result["status"] == "registered"
            hb = asyncio.run(heartbeat("node-1"))
            assert hb["status"] == "ok"
            agents = asyncio.run(list_agents())
            assert len(agents["node_agents"]) == 1
            assert agents["node_agents"][0]["node_id"] == "node-1"
        finally:
            os.chdir(prev)


def test_factory_project_create_defaults_and_rich_payloads():
    with tempfile.TemporaryDirectory() as td:
        prev = Path.cwd()
        os.chdir(td)
        try:
            app = create_api_app()
            create_project = _route(app, "/api/factory/projects", "POST")

            minimal = asyncio.run(create_project(SimpleNamespace(name="Quick Start", goal="Ship MVP")))
            rich = asyncio.run(
                create_project(
                    SimpleNamespace(
                        name="Structured",
                        goal="Ship enterprise controls",
                        description="rich setup",
                        business_context={"summary": "B2B SaaS"},
                        technical_preferences={"backend": {"language": "python"}},
                        architecture_preferences={"style": "layered"},
                        deployment_preferences={"target": "kubernetes"},
                        provider_preferences={"preferred_provider": "openai"},
                        permission_posture="balanced",
                        advanced_policy_json={"allow_pr_creation": True},
                    )
                )
            )

            session_factory = make_session_factory()
            with session_factory() as db:
                minimal_record = db.get(ProjectRecord, minimal["project_id"])
                rich_record = db.get(ProjectRecord, rich["project_id"])

                assert minimal_record is not None
                assert minimal_record.description == ""
                assert minimal_record.business_context.get("permission_posture") == "autonomous"
                assert minimal_record.business_context.get("provider_preferences") == {}
                assert minimal_record.business_context.get("advanced_policy_json") == {}
                assert minimal_record.technical_preferences == {}
                assert minimal_record.architecture_preferences == {}
                assert minimal_record.deployment_preferences == {}

                assert rich_record is not None
                assert rich_record.description == "rich setup"
                assert rich_record.business_context.get("summary") == "B2B SaaS"
                assert rich_record.business_context.get("permission_posture") == "balanced"
                assert rich_record.business_context.get("provider_preferences") == {"preferred_provider": "openai"}
                assert rich_record.business_context.get("advanced_policy_json") == {"allow_pr_creation": True}
                assert rich_record.technical_preferences == {"backend": {"language": "python"}}
                assert rich_record.architecture_preferences == {"style": "layered"}
                assert rich_record.deployment_preferences == {"target": "kubernetes"}
        finally:
            os.chdir(prev)
