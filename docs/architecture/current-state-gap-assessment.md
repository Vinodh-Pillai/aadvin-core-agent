# Current-State Assessment and Gap Report

## Current system snapshot (from repository inspection)
- Backend is a FastAPI application with mixed in-memory + SQLite persistence and a phased architecture (`api/app.py`, `workflow_engine.py`, `persistence/database.py`).
- DAG exists (`dag/models.py`) but dependency persistence and task lifecycle semantics are only partially enforced.
- Execution currently runs via per-command subprocess (`execution/runner.py`) with safety checks, not persistent shell sessions.
- Persona/versioning and websocket feed foundations already exist.
- Frontend contains a React dashboard shell with DAG and human review pages.

## Gap summary against target architecture
1. **Runtime foundation gap**
   - Missing persistent shell/session continuity and command transcript model.
   - Missing centralized `PermissionEngine` and workspace backend abstraction.
   - Missing unified tool registry/executor with workspace-scoped file tools.
2. **Orchestration kernel gap**
   - Missing strict task/goal/session state machines with transition enforcement.
   - Missing persisted typed factory task entities + explicit dependency edges for evolved DAG workflow.
   - Missing score-based scheduler and agent pool abstraction.
3. **Control-plane/API gap**
   - Existing APIs are goal-centric; target project/run/team/task model is not yet explicit.
4. **Evidence/validation/intelligence gap**
   - Evidence model and validator fabric are not first-class persisted entities.
   - Repo intelligence components are not yet formalized as persisted artifacts/services.

## Preservation strategy
- Preserve existing API behavior and phased features.
- Add new phase modules under `runtime/`, `orchestration_v2/`, and expanded persistence tables.
- Keep backward compatibility by additive migration, not destructive replacement.
