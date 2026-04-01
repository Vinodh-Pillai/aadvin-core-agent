# Migration Plan: Legacy Runtime -> Autonomous Factory Kernel

## Mapping old modules to new modules
- `execution/runner.py` -> `runtime/persistent_shell.py`, `runtime/tooling.py`, `runtime/permission_engine.py`.
- `dag/models.py` + workflow events -> `persistence/factory_models.py` + `orchestration_v2/task_lifecycle.py` + `orchestration_v2/orchestrator_service.py`.
- Existing persona/runtime components remain active and are integrated incrementally into AgentPool/Scheduler.

## Incremental phases
1. **Phase 1 (implemented in this change set)**
   - Persistent shell manager + command invocation persistence.
   - Host workspace backend with path validation and checkpoints.
   - Permission engine and tool executor with explicit approval state.
   - Architecture mode and delegation depth policy.
2. **Phase 2 baseline (implemented in this change set)**
   - Expanded persistence tables for project/run/task/dependency/event.
   - Task lifecycle service and score scheduler scaffolding.
   - Orchestrator service baseline for create/ready/assign lifecycle.
3. **Next phases**
   - API gateway expansion for full project/run/team endpoints.
   - Evidence model + validators + task completion gating.
   - Repo intelligence and strategy services.
   - UI dashboard evolution to explicit DAG + HITL inbox + stream panels.
