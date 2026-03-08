import json
import tempfile
import unittest
from types import SimpleNamespace

from aadvin_core_agent.orchestration.executor import GoalExecutor, default_runtime


class E2EExecutorTests(unittest.IsolatedAsyncioTestCase):
    async def test_execute_llm_step_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            runtime = default_runtime(db_path=f"{td}/e2e.db")
            executor = GoalExecutor(runtime)

            async def fake_route_request(messages, config, task_type="general"):
                _ = (messages, config, task_type)
                return {
                    "content": json.dumps(
                        {
                            "state_classification": "progressing",
                            "current_task_id": "task-1",
                            "command": "echo e2e-ok",
                            "command_safety": "safe",
                            "task_status": "in_progress",
                            "goal_status": "active",
                        }
                    )
                }

            runtime.model_orchestrator.route_request = fake_route_request
            config = SimpleNamespace(provider_type="ollama", endpoint_url="http://localhost", model_name="dummy", api_key=None, timeout=5, retry_count=0)

            result = await executor.execute_llm_step(goal_id="goal-e2e", llm_config=config, messages=[{"role": "user", "content": "run"}])

            self.assertEqual(result["command_result"]["exit_code"], 0)
            self.assertIn("e2e-ok", result["command_result"]["stdout"])
            replay = runtime.workflow_engine.replay("goal-e2e")
            self.assertEqual(replay["event_count"], 2)


if __name__ == "__main__":
    unittest.main()
