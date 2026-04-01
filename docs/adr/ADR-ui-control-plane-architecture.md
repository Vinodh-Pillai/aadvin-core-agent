# ADR: ui-control-plane-architecture

## Status
Accepted (initial)

## Context
Major evolution requires explicit typed contracts, persisted entities, and event-driven orchestration while preserving existing runtime behavior.

## Decision
Adopt additive architecture under new modules with strict state machines, persisted orchestration records, centralized permissioning, and future-ready execution interfaces.

## Consequences
- Enables incremental rollout without breaking existing endpoints.
- Establishes clear migration lane for runtime/orchestration/control-plane enhancements.
