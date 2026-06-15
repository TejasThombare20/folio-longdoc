"""orchestrator — coordinator that can run ANY step.

State-machine advancement is embedded in the step runner (each finished step computes
and enqueues the frontier), so this is a single combined worker rather than a separate
daemon. Useful as the simplest one-worker deploy; the v2 upgrade path is a dedicated
Dagster/Prefect/Temporal orchestrator.

Run: .venv/bin/uvicorn workers.orchestrator:app --port 8001
"""

from __future__ import annotations

from workers._worker_app import make_worker_app

app = make_worker_app("orchestrator", steps=None)
