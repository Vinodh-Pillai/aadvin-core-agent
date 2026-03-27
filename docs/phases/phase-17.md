# Phase 17 — Persona Registry + Runtime Governance Foundations

This phase introduces the first production-grade governance layer needed for a true multi-agent orchestration runtime.

## Delivered

1. **Persona Registry (backend)**
   - Added canonical personas for all required infrastructure/discovery/design/test/build/release/additional agents.
   - Added structured persona schema validation and policy checks:
     - `must_route_conflicts_to == consensus_agent`
     - `must_route_artifact_access_to == artifact_retrieval_agent`
   - Added persona persistence, versioning, audit logging, and rollback.

2. **Persona APIs**
   - `GET /api/personas`
   - `GET /api/personas/{agent_id}`
   - `POST /api/personas/{agent_id}/versions`
   - `POST /api/personas/{agent_id}/rollback`
   - Added websocket broadcast event `PERSONA_UPDATED`.

3. **Workflow linkage safety**
   - Goal runs now snapshot persona bindings (`agent_id -> version`) at run start.
   - Preserves traceability between in-flight runs and persona versions.

4. **ARA/Consensus-ready contracts**
   - Added explicit typed protocol contracts for:
     - agent invocation
     - artifact read/write requests
     - conflict reports
     - consensus decisions
     - human task creation
     - node execution attempts
     - DAG evolution records

5. **Frontend operational UX increment**
   - Added fixed top navigation.
   - Added dedicated goal details route shell: `/goals/:goalId`.
   - Added dedicated Persona Management page with:
     - persona list + search
     - editable JSON prompt/policy payload
     - version history + rollback actions

## Why this matters

This phase establishes the mandatory control plane that enforces explicit personas and prepares strict routing boundaries for ARA and Consensus. It also introduces version traceability between runtime workflow executions and persona policy versions, which is foundational for safe long-running orchestration.
