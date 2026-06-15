"""llm-worker — I/O, rate-limited LLM steps: Cleanup, Extract (Local Agent),
Entity-graph (Resolver + Vocabulary), Contradiction (Judge), Digest.

Run: .venv/bin/uvicorn workers.llm_worker:app --port 8003
"""

from __future__ import annotations

from workers._worker_app import make_worker_app

app = make_worker_app(
    "llm-worker",
    steps={"cleanup", "extract", "entity_graph", "contradiction", "digest"},
)
