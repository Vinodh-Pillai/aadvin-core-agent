# AadVin Core Agent

`aadvin-core-agent` is a phased-built autonomous agent runtime.

## Current Status

- ✅ Phase 0: Project skeleton
- ✅ Phase 1: Configuration and schemas
- ✅ Phase 2: LLM provider abstraction
- ✅ Phase 3: Environment scanner
- ✅ Phase 4: Task DAG manager
- ✅ Phase 4.5: Workflow engine (event sourcing)
- ✅ Phase 5: Command runner and safety guard
- ✅ Phase 6: Contract validator
- ✅ Phase 7: Repeated command detector
- ✅ Phase 8: Context manager
- ✅ Phase 9: Database persistence
- ✅ Phase 10: WebSocket streaming
- ✅ Phase 11: React + Tauri dashboard shell
- ✅ Phase 12: Task DAG visualization
- ✅ Phase 13: Human review modal
- ✅ Phase 14: Child agent scaffolding
- ✅ Phase 15: Self-improving learning engine
- ✅ Phase 16: Strategy engine
- ✅ Phase 17: Persona registry + runtime governance foundations

## Monorepo Layout

- `backend/` — Python runtime (`aadvin_core_agent`)
- `frontend/` — React + Tauri dashboard shell
- `docs/` — architecture and phased build notes

## Runtime configuration requirements

- Configuration is persisted in backend storage (`/api/config`) and reloaded by the UI on startup.
- Provider selection in the UI is a dropdown with provider-specific request formatting:
  - `ollama` uses `POST /api/chat` payload (`model`, `messages`, `stream: false`).
  - `openai-compatible` uses `POST /v1/chat/completions` payload (`model`, `messages`, `temperature: 0`) and optional bearer token.
- Goal runs must use saved configuration values when run payload fields are omitted.
- Goal detail DAG layout must remain stable between re-renders for the same data.
- Persona lifecycle is API-managed (`/api/personas`) with versioning, rollback, and websocket updates.

## Run Backend

```bash
python -m pip install -e .
python -m pip install uvicorn
PYTHONPATH=backend uvicorn aadvin_core_agent.main:create_app --factory --host 0.0.0.0 --port 8000 --reload
```

## Run Frontend

```bash
cd frontend
npm install
npm run dev
```

> Note: run frontend commands from `frontend/`, not repo root.
