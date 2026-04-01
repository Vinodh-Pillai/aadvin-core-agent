import tempfile
import unittest

from aadvin_core_agent.persistence.database import make_session_factory
from aadvin_core_agent.persistence.repositories import (
    ArtifactRepository,
    EvidenceRepository,
    GoalRunRepository,
    PermissionRequestRepository,
    ProjectRepository,
    TeamRepository,
)
from aadvin_core_agent.runtime.persistent_shell import PersistentShellManager


class RepositoryAndPersistentShellTests(unittest.IsolatedAsyncioTestCase):
    async def test_persistent_shell_continuity_and_transcript(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = f"{td}/runtime.db"
            shell = PersistentShellManager(db_path=db_path)
            session_id = await shell.create_session(workspace_root=td)

            await shell.execute(session_id, "mkdir -p nested && cd nested && pwd")
            second = await shell.execute(session_id, "pwd")
            third = await shell.execute(session_id, "export HELLO_AADVIN=world && echo $HELLO_AADVIN")
            await shell.execute(session_id, "echo $HELLO_AADVIN")

            transcript = shell.transcript(session_id)
            self.assertEqual(second.status, "completed")
            self.assertIn("nested", transcript[1]["stdout"])
            self.assertIn("world", transcript[2]["stdout"])
            self.assertIn("world", transcript[3]["stdout"])

            await shell.close_session(session_id)

    async def test_domain_repositories_cover_first_class_entities(self):
        with tempfile.TemporaryDirectory() as td:
            sf = make_session_factory(f"sqlite:///{td}/factory.db")

            projects = ProjectRepository(sf)
            runs = GoalRunRepository(sf)
            teams = TeamRepository(sf)
            artifacts = ArtifactRepository(sf)
            evidence = EvidenceRepository(sf)
            permissions = PermissionRequestRepository(sf)

            project = projects.add(id="p1", name="Aadvin", goal="Ship", description="desc")
            run = runs.add(id="r1", project_id=project.id, root_goal_text="Ship")
            team = teams.add(id="t1", project_id=project.id, name="core")
            artifacts.add(
                id="a1",
                project_id=project.id,
                goal_run_id=run.id,
                producer_task_id=None,
                artifact_type="report",
                title="Run report",
                description="summary",
                storage_uri="file:///tmp/report.md",
                content_hash="abc123",
            )
            evidence.add(
                id="e1",
                project_id=project.id,
                goal_run_id=run.id,
                task_id="task-1",
                evidence_type="test",
                status="passed",
                validator_name="TestValidator",
                summary="ok",
            )
            permissions.add(
                id="perm-1",
                project_id=project.id,
                goal_run_id=run.id,
                request_type="command_execution",
                reason="dangerous command",
            )

            self.assertEqual(runs.get("r1").project_id, project.id)
            self.assertEqual(teams.get(team.id).name, "core")
            self.assertEqual(len(artifacts.list(project_id=project.id)), 1)
            self.assertEqual(len(evidence.list(goal_run_id=run.id)), 1)
            self.assertEqual(len(permissions.list(status="open")), 1)


if __name__ == "__main__":
    unittest.main()
