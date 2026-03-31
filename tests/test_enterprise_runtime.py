import tempfile
import unittest
from pathlib import Path

from aadvin_core_agent.dag.evolution import evolve_dag
from aadvin_core_agent.dag.models import TaskDAG, TaskNode
from aadvin_core_agent.llm.json_extract import extract_last_json_object
from aadvin_core_agent.orchestration.node_runtime import NodeExecutionRuntime, create_goal_workspace


class EnterpriseRuntimeTests(unittest.TestCase):
    def test_json_extraction_strips_think_and_uses_last_object(self):
        raw = '<think>secret chain</think> {"a":1} noise {"status":"ok","retryable":false}'
        extracted = extract_last_json_object(raw)
        self.assertEqual(extracted.parsed["status"], "ok")

    def test_dag_evolution_modify_insert_remove(self):
        dag = TaskDAG(goal_id="g1", tasks=[TaskNode(task_id="n1", title="command_success", description="echo hi")])
        changed = evolve_dag(dag, "modify_node", "n1", {"description": "echo bye"}, "fix")
        self.assertTrue(changed.changed)
        inserted = evolve_dag(changed.dag, "insert_node", "n2", {"task_id": "n2", "title": "command_success", "description": "echo n2", "depends_on": ["n1"]}, "insert")
        self.assertTrue(inserted.changed)
        removed = evolve_dag(inserted.dag, "remove_node", "n2", {}, "remove")
        self.assertTrue(removed.changed)

    def test_node_loop_retry_and_human_task(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-loop", root=td)
            dag = TaskDAG(goal_id="goal-loop", tasks=[TaskNode(task_id="node1", title="command_success", description="python -c 'import sys; sys.exit(1)'")])
            runtime = NodeExecutionRuntime(goal_id="goal-loop", dag=dag, workspace=planning.code_repo, planning_manager=planning, max_attempts_per_node=2)
            result = runtime.run_ready_nodes()
            self.assertEqual(len(result["human_tasks"]), 0)
            self.assertGreaterEqual(len(result["attempts"]), 2)

    def test_error_feedback_loop_replanner_can_insert_node(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-replan", root=td)
            dag = TaskDAG(goal_id="goal-replan", tasks=[TaskNode(task_id="node1", title="command_success", description="ls definitely_missing_file")])

            def replanner(_failure):
                return {"decision": "add_new_node", "patch": {"task_id": "install-node", "title": "command_success", "description": "echo install", "depends_on": []}}

            runtime = NodeExecutionRuntime(
                goal_id="goal-replan",
                dag=dag,
                workspace=planning.code_repo,
                planning_manager=planning,
                max_attempts_per_node=1,
                failure_replanner=replanner,
            )
            result = runtime.run_ready_nodes()
            self.assertTrue(result["dag_changed"])
            self.assertGreaterEqual(result["dag_version"], 2)

    def test_executor_validator_integration_success(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-ok", root=td)
            dag = TaskDAG(goal_id="goal-ok", tasks=[TaskNode(task_id="node1", title="command_success", description="echo ok")])
            runtime = NodeExecutionRuntime(goal_id="goal-ok", dag=dag, workspace=planning.code_repo, planning_manager=planning, max_attempts_per_node=1)
            result = runtime.run_ready_nodes()
            self.assertEqual(len(result["human_tasks"]), 0)
            self.assertEqual(result["attempts"][0]["validator"]["status"], "success")

    def test_planning_repo_dag_version_written(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-plan", root=td)
            dag = TaskDAG(goal_id="goal-plan", tasks=[TaskNode(task_id="n1", title="command_success", description="echo hi")])
            file_path = planning.write_dag_version(1, dag, "initial")
            self.assertTrue(Path(file_path).exists())

    def test_executor_validator_share_runtime_paths_for_multi_project(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-paths", root=td)
            runtime = NodeExecutionRuntime(
                goal_id="goal-paths",
                dag=TaskDAG(goal_id="goal-paths", tasks=[]),
                workspace=planning.code_repo,
                planning_manager=planning,
                max_attempts_per_node=1,
            )
            project_a = planning.code_repo / "frontend"
            project_a.mkdir(parents=True, exist_ok=True)
            (project_a / "README.md").write_text("ok", encoding="utf-8")
            execution_result = {
                "exit_code": 0,
                "runtime_paths": {
                    "goal_root": str(planning.code_repo),
                    "project_roots": [str(project_a)],
                    "primary_project_root": str(project_a),
                    "artifact_root": str(planning.code_repo / "artifacts"),
                },
            }
            result = runtime.validators.validate("file_exists", {"path": "README.md"}, execution_result)
            self.assertEqual(result.status, "success")

    def test_failed_retry_rolls_back_workspace_state(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-rollback", root=td)
            dag = TaskDAG(goal_id="goal-rollback", tasks=[TaskNode(task_id="n1", title="command_success", description="mkdir stale_dir && exit 1")])
            runtime = NodeExecutionRuntime(goal_id="goal-rollback", dag=dag, workspace=planning.code_repo, planning_manager=planning, max_attempts_per_node=2)
            result = runtime.run_ready_nodes()
            self.assertEqual(len(result["human_tasks"]), 1)
            self.assertFalse((planning.code_repo / "stale_dir").exists())


if __name__ == "__main__":
    unittest.main()
