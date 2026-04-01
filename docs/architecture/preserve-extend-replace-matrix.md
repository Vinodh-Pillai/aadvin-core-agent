# Preserve / Extend / Replace Matrix (Phase A)

This matrix documents subsystem decisions before implementation changes, prioritizing behavioral compatibility.

| Subsystem | Decision | Why | Compatibility approach |
|---|---|---|---|
| DAG execution loop (`dag/*`, `orchestration/node_runtime.py`) | Preserve with extraction/refactor | Runtime loop, retries, dynamic DAG evolution are core differentiators and already useful. | Keep loop semantics; move policy and lifecycle enforcement behind services. |
| Failure classification | Preserve and extend | Existing categories are operationally valuable. | Retain existing categories while adding higher-level classification service contracts. |
| Checkpoint/rollback | Preserve with extraction/refactor | Existing rollback behavior is correct and safety-critical. | Keep workspace rollback logic, expose through workspace backend abstraction. |
| Human task action flow | Preserve and extend | Current action richness is valuable and must not regress into yes/no approvals. | Introduce typed HITL classes while keeping existing resolution options. |
| Persona versioning | Preserve and extend | Existing version history and rollback are correct and user-visible. | Keep version records and add first-class persona domain entity linkage. |
| Event streaming/timeline | Preserve with extraction/refactor | Existing event stream provides key observability. | Keep existing event emission and add typed run/task scoped event contracts. |
| Workspace analysis | Preserve and extend | Existing workspace state analysis is useful intelligence input. | Keep analyzer and layer richer intelligence services on top. |
| API layer orchestration logic | Partial and extend | Endpoints work, but service responsibilities are overly coupled. | Add service façade and repositories, keep endpoint signatures stable. |
| Runtime shell execution | Replace (default path), preserve fallback | Subprocess-per-command is insufficient for continuity. | Use persistent shell as default, fallback retained for unsupported action types. |
| Persistence model | Partial and extend | Legacy goal/task tables work but are too narrow. | Add first-class entity tables and repository layer without removing legacy tables. |
| Team/agent/scheduler | Partial and extend | Agentic runtime exists but lacks durable team model and scoring rationale persistence. | Add Team/Agent entities and score-based scheduler behind orchestrator services. |
| Tooling layer | Partial and extend | Baseline tooling exists, but lacks full contracts, journaling, and policy integration. | Keep working tools; harden with registry, policy gate, and invocation records. |
| Permissioning | Partial and extend | Heuristics exist but are not policy-grade. | Centralize in `PermissionEngine` and persist requests. |
| Validation | Partial and extend | Validation exists but is embedded in runtime. | Add validation fabric and evidence persistence while preserving validator behavior. |
| UI dashboard | Partial and extend | Existing DAG visualization shell is useful but not cockpit-grade. | Keep current surfaces and evolve toward richer operational control-plane views. |
