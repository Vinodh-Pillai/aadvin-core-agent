import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from aadvin_core_agent.api.app import create_api_app
from aadvin_core_agent.dag.models import TaskDAG, TaskNode
from aadvin_core_agent.orchestration.node_runtime import NodeExecutionRuntime, create_goal_workspace
from aadvin_core_agent.orchestration.workspace_state import WorkspaceStateAnalyzer, evaluate_node_readiness


class AgenticRuntimeTests(unittest.TestCase):
    def test_workspace_state_analyzer_detects_structural_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
            (root / "src").mkdir(parents=True)
            (root / "src" / "__init__.py").write_text("", encoding="utf-8")
            (root / "src" / "webcam.py").write_text("def initialize_webcam(): return True\n", encoding="utf-8")
            (root / "tests").mkdir(exist_ok=True)
            (root / "tests" / "test_webcam.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
            (root / "artifacts").mkdir(exist_ok=True)
            (root / "artifacts" / "contract.json").write_text("{}", encoding="utf-8")
            snapshot = WorkspaceStateAnalyzer(root).analyze()
            self.assertIn("pyproject.toml", snapshot.dependency_manifests)
            self.assertIn("src", snapshot.source_packages)
            self.assertIn("src/webcam.py", snapshot.modules)
            self.assertIn("tests/test_webcam.py", snapshot.tests)
            self.assertIn("artifacts/contract.json", snapshot.artifacts)

    def test_readiness_gate_blocks_execution_until_prerequisites_exist(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-ready", root=td)
            node = TaskNode(
                task_id="initialize-webcam",
                title="command_success",
                description="python -c 'import src.webcam'",
                preconditions={"required_directories": ["src"], "required_files": ["src/__init__.py"], "required_modules": ["src/webcam.py"]},
            )
            dag = TaskDAG(goal_id="goal-ready", tasks=[node])
            snapshot = WorkspaceStateAnalyzer(planning.code_repo).analyze()
            ready, blockers = evaluate_node_readiness(node, dag, snapshot)
            self.assertFalse(ready)
            self.assertTrue(any("missing module: src/webcam.py" in b for b in blockers))

            runtime = NodeExecutionRuntime(goal_id="goal-ready", dag=dag, workspace=planning.code_repo, planning_manager=planning, max_attempts_per_node=1)
            result = runtime.run_ready_nodes()
            self.assertTrue(result["dag_changed"])
            self.assertGreaterEqual(result["dag_version"], 2)

    def test_module_not_found_classifies_and_enables_graph_repair(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-mod", root=td)
            dag = TaskDAG(goal_id="goal-mod", tasks=[TaskNode(task_id="node1", title="command_success", description="python -c \"import src.webcam\"")])

            def replanner(failure):
                if failure.get("failure_classification") in {"missing_source_package", "missing_module", "plan_deficiency"}:
                    return {
                        "decision": "add_new_node",
                        "patch": {"task_id": "create-src-package-manual", "title": "run_command", "description": "mkdir -p src && touch src/__init__.py", "depends_on": []},
                    }
                return {"decision": "retry_same_node"}

            runtime = NodeExecutionRuntime(goal_id="goal-mod", dag=dag, workspace=planning.code_repo, planning_manager=planning, max_attempts_per_node=1, failure_replanner=replanner)
            result = runtime.run_ready_nodes()
            self.assertTrue(result["dag_changed"])
            self.assertTrue(any(t["task_id"] == "create-src-package-manual" for t in result["dag"]["tasks"]))

    def test_invalid_command_rejected_without_execution(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-invalid-cmd", root=td)
            dag = TaskDAG(goal_id="goal-invalid-cmd", tasks=[TaskNode(task_id="n1", title="command_success", description="echo ignored")])

            runtime = NodeExecutionRuntime(
                goal_id="goal-invalid-cmd",
                dag=dag,
                workspace=planning.code_repo,
                planning_manager=planning,
                max_attempts_per_node=1,
                node_planner=lambda *_args: {"type": "run_command", "payload": {"command": "create a file for me"}},
            )
            result = runtime.run_ready_nodes()
            self.assertEqual(len(result["attempts"]), 0)
            self.assertEqual(len(result["human_tasks"]), 1)
            self.assertEqual(result["human_tasks"][0]["type"], "FIX_COMMAND")

    def test_live_dag_events_and_rollbacks_exposed(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-events", root=td)
            dag = TaskDAG(goal_id="goal-events", tasks=[TaskNode(task_id="n1", title="command_success", description="mkdir stale && exit 1")])
            events = []
            runtime = NodeExecutionRuntime(
                goal_id="goal-events",
                dag=dag,
                workspace=planning.code_repo,
                planning_manager=planning,
                max_attempts_per_node=2,
                event_callback=lambda et, body: events.append((et, body)),
            )
            result = runtime.run_ready_nodes()
            self.assertTrue(any(et == "ROLLBACK_APPLIED" for et, _ in events))
            self.assertGreaterEqual(len(result["rollbacks"]), 1)
            self.assertFalse((planning.code_repo / "stale").exists())

    def test_human_task_actionable_resolution_and_goal_summary(self):
        app = create_api_app()
        create_goal = list_goals = run_goal = None
        resolve = None
        get_goal = None
        for route in app.routes:
            if getattr(route, "path", None) == "/api/goals" and "POST" in route.methods:
                create_goal = route.endpoint
            if getattr(route, "path", None) == "/api/goals" and "GET" in route.methods:
                list_goals = route.endpoint
            if getattr(route, "path", None) == "/api/goals/{goal_id}/run":
                run_goal = route.endpoint
            if getattr(route, "path", None) == "/api/goals/{goal_id}/human-tasks/{task_id}/resolve":
                resolve = route.endpoint
            if getattr(route, "path", None) == "/api/goals/{goal_id}" and "GET" in route.methods:
                get_goal = route.endpoint

        created = asyncio.run(create_goal(SimpleNamespace(title="Need HITL", description="force invalid command path")))
        goal_id = created["goal_id"]
        run_result = asyncio.run(
            run_goal(
                goal_id,
                SimpleNamespace(
                    goal_prompt="invalid workflow",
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
        goal = asyncio.run(get_goal(goal_id))
        listed = asyncio.run(list_goals(None))
        self.assertIn(run_result["status"], {"completed", "paused-human-review"})
        self.assertTrue(listed["goals"][0]["processing_summary"])
        if goal.get("human_tasks"):
            task_id = goal["human_tasks"][0]["id"]
            resolution = asyncio.run(
                resolve(
                    goal_id,
                    task_id,
                    SimpleNamespace(type="RESUME_WITH_FEEDBACK", command="echo patched", file_path=None, file_content=None, input_value="resume", approve=True),
                )
            )
            self.assertEqual(resolution["status"], "accepted")


if __name__ == "__main__":
    unittest.main()
