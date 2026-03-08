import tempfile
import unittest

from aadvin_core_agent.agents.child_agents import ChildAgentManager
from aadvin_core_agent.core.context_manager import ContextManager, ContextSnapshot
from aadvin_core_agent.execution.repeat_detector import normalize_command, RepeatedCommandDetector
from aadvin_core_agent.execution.safety import is_command_allowed
from aadvin_core_agent.learning_engine import LearningEngine
from aadvin_core_agent.strategy_engine import StrategyEngine
from aadvin_core_agent.workflow_engine import WorkflowEngine


class RuntimeComponentTests(unittest.TestCase):
    def test_repeat_normalization(self):
        self.assertEqual(normalize_command("python -m pip install fastapi"), "pip install fastapi")
        detector = RepeatedCommandDetector()
        self.assertFalse(detector.is_repeated("pip install fastapi"))
        self.assertTrue(detector.is_repeated("python -m pip install fastapi"))

    def test_safety_guard(self):
        allowed, _ = is_command_allowed("echo hello")
        self.assertTrue(allowed)
        allowed, reason = is_command_allowed("rm -rf /")
        self.assertFalse(allowed)
        self.assertEqual(reason, "rm -rf /")

    def test_context_compaction(self):
        manager = ContextManager(token_limit=100, compaction_threshold=0.5)
        self.assertTrue(manager.add_tokens(60))
        summary = manager.compact(ContextSnapshot(
            goal="Build API",
            dag_state="in_progress",
            completed_tasks=["t1"],
            remaining_tasks=["t2"],
            command_history=["echo 1"],
            dependency_installs=["pip install fastapi"],
            failure_patterns=[],
            approvals=[],
        ))
        self.assertIn("Goal: Build API", summary)

    def test_workflow_learning_strategy(self):
        with tempfile.TemporaryDirectory() as td:
            db = f"{td}/test.db"
            wf = WorkflowEngine(db)
            wf.append_event("g1", "GOAL_CREATED", {"goal": "x"})
            replay = wf.replay("g1")
            self.assertEqual(replay["event_count"], 1)

            learn = LearningEngine(db)
            learn.record(
                command="pip install fastapi",
                environment_signature="linux-py311",
                goal_type="setup",
                task_type="dependency_install",
                result="ok",
                failure_signature=None,
                recovery_strategy=None,
                success_flag=True,
            )
            suggestion = learn.suggest("pip install fastapi", "linux-py311")
            self.assertTrue(suggestion["known"])

            strategy = StrategyEngine(db)
            r1 = strategy.record_success("setup api", "{\"tasks\":[]}")
            r2 = strategy.record_success("setup api", "{\"tasks\":[]}")
            r3 = strategy.record_success("setup api", "{\"tasks\":[]}")
            self.assertFalse(r1["promoted"])
            self.assertFalse(r2["promoted"])
            self.assertTrue(r3["promoted"])

    def test_child_agents(self):
        manager = ChildAgentManager()
        manager.spawn("child-1", "dependency-specialist")
        self.assertEqual(len(manager.list_agents()), 1)


if __name__ == "__main__":
    unittest.main()
