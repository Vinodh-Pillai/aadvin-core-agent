import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from aadvin_core_agent.api.app import create_api_app


class GoalFlowTests(unittest.TestCase):
    def test_create_run_search_delete_goal(self):
        with tempfile.TemporaryDirectory() as td:
            prev = Path.cwd()
            os.chdir(td)
            try:
                app = create_api_app()
                create_goal = list_goals = run_goal = delete_goal = get_goal = None
                for route in app.routes:
                    if getattr(route, "path", None) == "/api/goals" and "POST" in route.methods:
                        create_goal = route.endpoint
                    if getattr(route, "path", None) == "/api/goals" and "GET" in route.methods:
                        list_goals = route.endpoint
                    if getattr(route, "path", None) == "/api/goals/{goal_id}/run":
                        run_goal = route.endpoint
                    if getattr(route, "path", None) == "/api/goals/{goal_id}" and "DELETE" in route.methods:
                        delete_goal = route.endpoint
                    if getattr(route, "path", None) == "/api/goals/{goal_id}" and "GET" in route.methods:
                        get_goal = route.endpoint

                created = asyncio.run(create_goal(SimpleNamespace(title="Ship docs", description="release notes")))
                goal_id = created["goal_id"]

                listed = asyncio.run(list_goals(None))
                self.assertEqual(len(listed["goals"]), 1)
                filtered = asyncio.run(list_goals("docs"))
                self.assertEqual(len(filtered["goals"]), 1)

                run_response = asyncio.run(
                    run_goal(
                        goal_id,
                        SimpleNamespace(
                            goal_prompt="echo autonomous",
                            provider_type="ollama",
                            endpoint_url="http://localhost:11434",
                            model_name="mock-model",
                            api_key=None,
                            timeout=1,
                            retry_count=0,
                            max_steps_per_goal=5,
                            max_retries_per_task=1,
                            max_backtracks_per_task=1,
                        ),
                    )
                )
                self.assertIn(run_response["status"], {"completed", "paused-human-review"})

                goal_payload = asyncio.run(get_goal(goal_id))
                self.assertIn("dag", goal_payload)

                deleted = asyncio.run(delete_goal(goal_id))
                self.assertEqual(deleted["status"], "deleted")
                listed_after = asyncio.run(list_goals(None))
                self.assertEqual(len(listed_after["goals"]), 0)
            finally:
                os.chdir(prev)


if __name__ == "__main__":
    unittest.main()
