import asyncio
import tempfile
import unittest

from aadvin_core_agent.domain.models import TaskState
from aadvin_core_agent.orchestration_v2.agent_pool import AgentDefinition, AgentPool, ScoreScheduler, TaskEnvelope
from aadvin_core_agent.orchestration_v2.task_lifecycle import InvalidTransitionError, TaskLifecycleService
from aadvin_core_agent.runtime.permission_engine import PermissionEngine
from aadvin_core_agent.runtime.persistent_shell import PersistentShellManager
from aadvin_core_agent.runtime.policies import ArchitectureModePolicy, DelegationRequest, DelegationTool
from aadvin_core_agent.runtime.workspace_backend import HostWorkspaceBackend, WorkspacePathError


class FactoryPhaseTests(unittest.TestCase):
    def test_task_lifecycle_transitions(self):
        lifecycle = TaskLifecycleService()
        self.assertEqual(lifecycle.transition(TaskState.DRAFT, TaskState.QUEUED), TaskState.QUEUED)
        with self.assertRaises(InvalidTransitionError):
            lifecycle.transition(TaskState.DRAFT, TaskState.RUNNING)

    def test_scheduler_scoring(self):
        pool = AgentPool()
        pool.register(AgentDefinition(id="a1", role="implementer", capabilities={"code", "test"}, historical_success=0.8))
        pool.register(AgentDefinition(id="a2", role="implementer", capabilities={"test"}, historical_success=0.4))
        decision = ScoreScheduler().select(
            TaskEnvelope(id="t1", task_type="implementation", required_capabilities={"code"}),
            pool.list_available(),
        )
        self.assertEqual(decision.agent_id, "a1")

    def test_permission_engine(self):
        engine = PermissionEngine()
        self.assertEqual(engine.evaluate_command("echo ok").decision.value, "allow")
        self.assertEqual(engine.evaluate_command("rm -rf build").decision.value, "require_human")

    def test_workspace_scoping(self):
        with tempfile.TemporaryDirectory() as td:
            backend = HostWorkspaceBackend()
            backend.prepare_workspace(td)
            backend.write_file(td, "a/b.txt", "hello")
            self.assertEqual(backend.read_file(td, "a/b.txt"), "hello")
            with self.assertRaises(WorkspacePathError):
                backend.validate_path(td, "../escape.txt")

    def test_architecture_mode_and_delegation_depth(self):
        policy = ArchitectureModePolicy()
        self.assertTrue(policy.validate_tool("read_file"))
        self.assertFalse(policy.validate_tool("write_file"))

        delegator = DelegationTool(max_depth=2)
        payload = delegator.create_child_task_payload(DelegationRequest(parent_task_id="p1", title="child", description="desc", depth=1))
        self.assertEqual(payload["parent_task_id"], "p1")
        with self.assertRaises(ValueError):
            delegator.create_child_task_payload(DelegationRequest(parent_task_id="p1", title="child", description="desc", depth=2))

    def test_persistent_shell_continuity(self):
        async def _run():
            with tempfile.TemporaryDirectory() as td:
                manager = PersistentShellManager(db_path=f"{td}/runtime.db")
                session_id = await manager.create_session(workspace_root=td)
                await manager.execute(session_id, "pwd > current_dir.txt")
                await manager.execute(session_id, "cat current_dir.txt")
                transcript = manager.transcript(session_id)
                self.assertGreaterEqual(len(transcript), 2)
                await manager.close_session(session_id)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
