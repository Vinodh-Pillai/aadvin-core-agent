import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from aadvin_core_agent.api.app import create_api_app


class PersonaRegistryTests(unittest.TestCase):
    def _route(self, app, path, method="GET"):
        for route in app.routes:
            if getattr(route, "path", None) == path and method in getattr(route, "methods", set()):
                return route.endpoint
        self.fail(f"route not found: {method} {path}")

    def test_persona_bootstrap_edit_and_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            prev = Path.cwd()
            os.chdir(td)
            try:
                app = create_api_app()
                list_personas = self._route(app, "/api/personas", "GET")
                get_persona = self._route(app, "/api/personas/{agent_id}", "GET")
                save_version = self._route(app, "/api/personas/{agent_id}/versions", "POST")
                rollback = self._route(app, "/api/personas/{agent_id}/rollback", "POST")

                seeded = asyncio.run(list_personas(None))
                self.assertGreaterEqual(len(seeded["personas"]), 19)
                self.assertTrue(any(p["agent_id"] == "consensus_agent" for p in seeded["personas"]))

                current = asyncio.run(get_persona("requirements_builder"))["persona"]
                current["persona_prompt"] = "Updated prompt for test coverage."
                current["status"] = "active"

                saved = asyncio.run(
                    save_version(
                        "requirements_builder",
                        SimpleNamespace(payload=current, change_note="update prompt", actor="test"),
                    )
                )
                self.assertTrue(saved["ok"])
                self.assertEqual(saved["version"], 2)

                rolled = asyncio.run(rollback("requirements_builder", SimpleNamespace(version=1, actor="test")))
                self.assertTrue(rolled["ok"])
                self.assertEqual(rolled["active_version"], 1)
            finally:
                os.chdir(prev)

    def test_persona_validation_rejects_invalid_routing(self):
        with tempfile.TemporaryDirectory() as td:
            prev = Path.cwd()
            os.chdir(td)
            try:
                app = create_api_app()
                get_persona = self._route(app, "/api/personas/{agent_id}", "GET")
                save_version = self._route(app, "/api/personas/{agent_id}/versions", "POST")
                persona = asyncio.run(get_persona("planner"))["persona"]
                persona["authority_scope"]["must_route_conflicts_to"] = "human"
                with self.assertRaises(Exception):
                    asyncio.run(save_version("planner", SimpleNamespace(payload=persona, change_note="bad", actor="test")))
            finally:
                os.chdir(prev)

    def test_goal_run_tracks_persona_bindings(self):
        with tempfile.TemporaryDirectory() as td:
            prev = Path.cwd()
            os.chdir(td)
            try:
                app = create_api_app()
                create_goal = self._route(app, "/api/goals", "POST")
                run_goal = self._route(app, "/api/goals/{goal_id}/run", "POST")
                get_goal = self._route(app, "/api/goals/{goal_id}", "GET")
                created = asyncio.run(create_goal(SimpleNamespace(title="bind personas", description="test bindings")))
                goal_id = created["goal_id"]
                asyncio.run(
                    run_goal(
                        goal_id,
                        SimpleNamespace(
                            goal_prompt="echo bindings",
                            provider_type="ollama",
                            endpoint_url="http://localhost:11434",
                            model_name="mock-model",
                            api_key=None,
                            timeout=1,
                            retry_count=0,
                            max_steps_per_goal=3,
                            max_retries_per_task=1,
                            max_backtracks_per_task=1,
                        ),
                    )
                )
                payload = asyncio.run(get_goal(goal_id))
                self.assertIn("persona_bindings", payload)
                self.assertIn("global_orchestrator", payload["persona_bindings"])
            finally:
                os.chdir(prev)


if __name__ == "__main__":
    unittest.main()
