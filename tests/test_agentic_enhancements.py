import tempfile
from pathlib import Path

from aadvin_core_agent.dag.models import TaskDAG, TaskNode
from aadvin_core_agent.orchestration.node_runtime import NodeExecutionRuntime, StepPatchJournalEntry, create_goal_workspace


def test_retry_prompt_shape_contains_workspace_state_sections():
    with tempfile.TemporaryDirectory() as td:
        planning = create_goal_workspace("goal-prompt", root=td)
        runtime = NodeExecutionRuntime(
            goal_id="goal-prompt",
            dag=TaskDAG(goal_id="goal-prompt", tasks=[]),
            workspace=planning.code_repo,
            planning_manager=planning,
        )
        summary = runtime.workspace_state.world_state_summary(next_objective="create src/main.py", why_failed="missing file")
        assert "what already succeeded" in summary
        assert "what currently exists in workspace" in summary
        assert "what should not be repeated" in summary


def test_existing_directory_adds_retry_constraint_and_avoids_blind_mkdir_retry():
    with tempfile.TemporaryDirectory() as td:
        planning = create_goal_workspace("goal-mkdir", root=td)
        (planning.code_repo / "stickman-app").mkdir(parents=True, exist_ok=True)
        dag = TaskDAG(goal_id="goal-mkdir", tasks=[TaskNode(task_id="n1", title="command_success", description="mkdir stickman-app")])
        runtime = NodeExecutionRuntime(goal_id="goal-mkdir", dag=dag, workspace=planning.code_repo, planning_manager=planning, max_attempts_per_node=1)
        runtime._refresh_workspace_state(command="mkdir stickman-app", command_ok=False)
        assert any("do not recreate existing directories" in c for c in runtime.workspace_state.retry_constraints)


def test_contract_validation_does_not_treat_node_id_as_file_path():
    with tempfile.TemporaryDirectory() as td:
        planning = create_goal_workspace("goal-contract", root=td)
        (planning.code_repo / "app.py").write_text("print('ok')", encoding="utf-8")
        node = TaskNode(
            task_id="load_model",
            title="command_success",
            description="python app.py",
            contract={"title": "Load model", "purpose": "runtime init", "owner_agent": "executor", "expected_outputs": ["app.py"], "inputs": [], "validation_contract": {}, "recovery_policy": {}, "success_criteria": []},
        )
        runtime = NodeExecutionRuntime(goal_id="goal-contract", dag=TaskDAG(goal_id="goal-contract", tasks=[node]), workspace=planning.code_repo, planning_manager=planning, max_attempts_per_node=1)
        result = runtime.validators.validate_contract(node.contract.model_dump(mode="json"), {"runtime_paths": {"project_roots": [str(planning.code_repo)]}})
        assert result is not None
        assert result.status == "success"


def test_step_scoped_checkpoint_reverts_touched_files_only():
    with tempfile.TemporaryDirectory() as td:
        planning = create_goal_workspace("goal-rollback-step", root=td)
        keep = planning.code_repo / "keep.txt"
        keep.write_text("keep", encoding="utf-8")
        dag = TaskDAG(goal_id="goal-rollback-step", tasks=[TaskNode(task_id="n1", title="write_file", description="write")])
        runtime = NodeExecutionRuntime(goal_id="goal-rollback-step", dag=dag, workspace=planning.code_repo, planning_manager=planning, max_attempts_per_node=1)
        runtime.patch_journal.append(
            StepPatchJournalEntry(
                checkpoint_id="n1-a1",
                node_id="n1",
                attempt=1,
                operation_category="file_write",
                files_created=["temp.txt"],
            )
        )
        (planning.code_repo / "temp.txt").write_text("temp", encoding="utf-8")
        payload = runtime._restore_step_scoped(runtime.patch_journal[-1], "test")
        assert payload["restore_mode"] == "step-scoped"
        assert keep.exists()
        assert not (planning.code_repo / "temp.txt").exists()
