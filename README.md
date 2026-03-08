# AadVin Core Agent

`aadvin-core-agent` is a phased-built autonomous agent runtime.

## Current Status

- ✅ Phase 0: Project skeleton initialized.
- ✅ Phase 1: Configuration and schemas initialized.
- ✅ Phase 2: LLM provider abstraction initialized.
- ✅ Phases 3-16: Implemented incrementally (scanner, DAG/workflow, execution safety, contract, persistence, streaming, dashboard, HITL, child agents, learning, strategy).

## Monorepo Layout

- `backend/` — Python runtime (`aadvin_core_agent`)
- `frontend/` — React + Tauri dashboard shell
- `docs/` — architecture and phased build notes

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
