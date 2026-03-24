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
        self.assertIn("<think>", extracted.raw)

    def test_dag_evolution_modify_node(self):
        dag = TaskDAG(goal_id="g1", tasks=[TaskNode(task_id="n1", title="command_success", description="echo hi")])
        evolved = evolve_dag(dag, "modify_node", "n1", {"description": "echo bye"}, "fix node")
        self.assertTrue(evolved.changed)
        self.assertEqual(evolved.dag.tasks[0].description, "echo bye")

    def test_node_loop_retry_and_human_task(self):
        with tempfile.TemporaryDirectory() as td:
            planning = create_goal_workspace("goal-loop", root=td)
            dag = TaskDAG(goal_id="goal-loop", tasks=[TaskNode(task_id="node1", title="command_success", description="exit 1")])
            runtime = NodeExecutionRuntime(goal_id="goal-loop", dag=dag, workspace=planning.code_repo, planning_manager=planning, max_attempts_per_node=2)
            result = runtime.run_ready_nodes()
            self.assertGreaterEqual(len(result["attempts"]), 1)
            self.assertEqual(len(result["human_tasks"]), 1)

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


if __name__ == "__main__":
    unittest.main()
