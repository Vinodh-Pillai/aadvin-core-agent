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
                        runtime = route.endpoint.__closure__[5].cell_contents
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
                self.assertIn("LLM_REQUEST_SENT", event_types)
                self.assertIn("LLM_RESPONSE_RECEIVED", event_types)
                self.assertIn("CONTRACT_VALID", event_types)
            finally:
                os.chdir(prev)


if __name__ == "__main__":
    unittest.main()
