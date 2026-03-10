import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from aadvin_core_agent.api.app import create_api_app


class GoalFlowTests(unittest.TestCase):
    def test_create_and_run_goal_with_mock_llm_contract(self):
        with tempfile.TemporaryDirectory() as td:
            prev = Path.cwd()
            os.chdir(td)
            try:
                app = create_api_app()

                create_goal_endpoint = None
                run_goal_endpoint = None
                list_goals_endpoint = None
                get_events_endpoint = None
                runtime = None
                for route in app.routes:
                    if getattr(route, "path", None) == "/api/goals":
                        if "POST" in route.methods:
                            create_goal_endpoint = route.endpoint
                        if "GET" in route.methods:
                            list_goals_endpoint = route.endpoint
                    elif getattr(route, "path", None) == "/api/goals/{goal_id}/run":
                        run_goal_endpoint = route.endpoint
                        for cell in route.endpoint.__closure__ or []:
                            candidate = cell.cell_contents
                            if hasattr(candidate, "model_orchestrator"):
                                runtime = candidate
                                break
                    elif getattr(route, "path", None) == "/api/goals/{goal_id}/events":
                        get_events_endpoint = route.endpoint

                self.assertIsNotNone(create_goal_endpoint)
                self.assertIsNotNone(run_goal_endpoint)
                self.assertIsNotNone(list_goals_endpoint)
                self.assertIsNotNone(get_events_endpoint)
                self.assertIsNotNone(runtime)

                async def fake_route_request(*, messages, config):
                    self.assertTrue(messages)
                    return {
                        "content": '{"state_classification":"progressing","current_task_id":"task-1","command":"echo hello","command_safety":"safe","task_status":"in_progress","goal_status":"active"}',
                        "raw": {"provider": "mock"},
                    }

                runtime.model_orchestrator.route_request = fake_route_request

                created = asyncio.run(create_goal_endpoint(SimpleNamespace(title="Ship docs", description="Complete release notes")))
                goal_id = created["goal_id"]

                run_response = asyncio.run(
                    run_goal_endpoint(
                        goal_id,
                        SimpleNamespace(
                            goal_prompt="Ship docs",
                            provider_type="ollama",
                            endpoint_url="http://localhost:11434",
                            model_name="mock-model",
                            api_key=None,
                            timeout=60,
                            retry_count=2,
                            max_steps_per_goal=50,
                            max_retries_per_task=3,
                            max_backtracks_per_task=3,
                        ),
                    )
                )

                self.assertEqual(run_response["status"], "in_progress")
                goals_payload = asyncio.run(list_goals_endpoint())
                self.assertEqual(len(goals_payload["goals"]), 1)

                events_payload = asyncio.run(get_events_endpoint(goal_id))
                event_types = [evt["event_type"] for evt in events_payload["events"]]
                self.assertIn("GOAL_CREATED", event_types)
                self.assertIn("GOAL_RUN_REQUESTED", event_types)
                self.assertIn("LLM_REQUEST_SENT", event_types)
                self.assertIn("LLM_RESPONSE_RECEIVED", event_types)
                self.assertIn("CONTRACT_VALID", event_types)

                llm_request_event = next(evt for evt in events_payload["events"] if evt["event_type"] == "LLM_REQUEST_SENT")
                self.assertIn("expected_contract", llm_request_event["payload"])
                self.assertIn("state_classification", llm_request_event["payload"]["expected_contract"])
                self.assertIn("curl", llm_request_event["payload"])
            finally:
                os.chdir(prev)

    def test_ci_only_mock_response_is_used_when_ci_true(self):
        with tempfile.TemporaryDirectory() as td:
            prev = Path.cwd()
            prior_ci = os.environ.get("CI")
            prior_mock = os.environ.get("AADVIN_MOCK_LLM_RESPONSE")
            os.chdir(td)
            try:
                os.environ["CI"] = "true"
                os.environ["AADVIN_MOCK_LLM_RESPONSE"] = '{"state_classification":"progressing","current_task_id":"task-ci","command":"echo ci","command_safety":"safe","task_status":"in_progress","goal_status":"active"}'
                app = create_api_app()

                create_goal_endpoint = None
                run_goal_endpoint = None
                get_events_endpoint = None
                for route in app.routes:
                    if getattr(route, "path", None) == "/api/goals" and "POST" in route.methods:
                        create_goal_endpoint = route.endpoint
                    elif getattr(route, "path", None) == "/api/goals/{goal_id}/run":
                        run_goal_endpoint = route.endpoint
                    elif getattr(route, "path", None) == "/api/goals/{goal_id}/events":
                        get_events_endpoint = route.endpoint

                created = asyncio.run(create_goal_endpoint(SimpleNamespace(title="Mock CI", description="CI run")))
                goal_id = created["goal_id"]
                run_response = asyncio.run(
                    run_goal_endpoint(
                        goal_id,
                        SimpleNamespace(
                            goal_prompt="Mock CI",
                            provider_type="ollama",
                            endpoint_url="http://localhost:11434",
                            model_name="mock-model",
                            api_key=None,
                            timeout=60,
                            retry_count=2,
                            max_steps_per_goal=50,
                            max_retries_per_task=3,
                            max_backtracks_per_task=3,
                        ),
                    )
                )
                self.assertEqual(run_response["status"], "in_progress")
                events_payload = asyncio.run(get_events_endpoint(goal_id))
                event_types = [evt["event_type"] for evt in events_payload["events"]]
                self.assertIn("LLM_RESPONSE_MOCKED", event_types)
                self.assertIn("CONTRACT_VALID", event_types)
            finally:
                if prior_ci is None:
                    os.environ.pop("CI", None)
                else:
                    os.environ["CI"] = prior_ci
                if prior_mock is None:
                    os.environ.pop("AADVIN_MOCK_LLM_RESPONSE", None)
                else:
                    os.environ["AADVIN_MOCK_LLM_RESPONSE"] = prior_mock
                os.chdir(prev)

    def test_runtime_configuration_can_be_saved_and_applied_to_goal_runs(self):
        with tempfile.TemporaryDirectory() as td:
            prev = Path.cwd()
            os.chdir(td)
            try:
                app = create_api_app()

                create_goal_endpoint = None
                run_goal_endpoint = None
                get_config_endpoint = None
                update_config_endpoint = None
                runtime = None
                for route in app.routes:
                    if getattr(route, "path", None) == "/api/goals" and "POST" in route.methods:
                        create_goal_endpoint = route.endpoint
                    elif getattr(route, "path", None) == "/api/goals/{goal_id}/run":
                        run_goal_endpoint = route.endpoint
                        for cell in route.endpoint.__closure__ or []:
                            candidate = cell.cell_contents
                            if hasattr(candidate, "model_orchestrator"):
                                runtime = candidate
                                break
                    elif getattr(route, "path", None) == "/api/config" and "GET" in route.methods:
                        get_config_endpoint = route.endpoint
                    elif getattr(route, "path", None) == "/api/config" and "PUT" in route.methods:
                        update_config_endpoint = route.endpoint

                self.assertIsNotNone(create_goal_endpoint)
                self.assertIsNotNone(run_goal_endpoint)
                self.assertIsNotNone(get_config_endpoint)
                self.assertIsNotNone(update_config_endpoint)
                self.assertIsNotNone(runtime)

                captured = {}

                async def fake_route_request(*, messages, config):
                    captured["provider_type"] = config.provider_type
                    captured["endpoint_url"] = config.endpoint_url
                    captured["model_name"] = config.model_name
                    captured["timeout"] = config.timeout
                    return {
                        "content": '{"state_classification":"progressing","current_task_id":"task-1","command":"echo hello","command_safety":"safe","task_status":"in_progress","goal_status":"active"}',
                        "raw": {"provider": "mock"},
                    }

                runtime.model_orchestrator.route_request = fake_route_request

                updated = asyncio.run(
                    update_config_endpoint(
                        SimpleNamespace(
                            llm={
                                "provider_type": "openai_compatible",
                                "endpoint_url": "http://localhost:8080",
                                "model_name": "gpt-4o-mini",
                                "api_key": "top-secret",
                                "timeout": 120,
                                "retry_count": 1,
                            },
                            execution={
                                "max_steps_per_goal": 33,
                                "max_retries_per_task": 4,
                                "max_backtracks_per_task": 5,
                            },
                        )
                    )
                )
                self.assertEqual(updated["llm"]["provider_type"], "openai_compatible")

                loaded = asyncio.run(get_config_endpoint())
                self.assertEqual(loaded["llm"]["endpoint_url"], "http://localhost:8080")

                created = asyncio.run(create_goal_endpoint(SimpleNamespace(title="Persisted config", description="reuse saved runtime config")))
                goal_id = created["goal_id"]

                asyncio.run(
                    run_goal_endpoint(
                        goal_id,
                        SimpleNamespace(
                            goal_prompt="run with persisted config",
                            provider_type=None,
                            endpoint_url="http://hardcoded-should-not-be-used:9999",
                            model_name=None,
                            api_key=None,
                            timeout=None,
                            retry_count=None,
                            max_steps_per_goal=None,
                            max_retries_per_task=None,
                            max_backtracks_per_task=None,
                        ),
                    )
                )

                self.assertEqual(captured["provider_type"], "openai_compatible")
                self.assertTrue(str(captured["endpoint_url"]).startswith("http://localhost:8080"))
                self.assertEqual(captured["model_name"], "gpt-4o-mini")
                self.assertEqual(captured["timeout"], 120)
            finally:
                os.chdir(prev)

if __name__ == "__main__":
    unittest.main()
