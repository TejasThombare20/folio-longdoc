"""Per-service entrypoints (§11).

One shared codebase, five deployable units grouped by resource profile. Each is a
uvicorn FastAPI app:

  api.py          api-gateway   — upload, status, query (public, low-latency)
  orchestrator.py orchestrator  — runs any step (combined coordinator / simple deploy)
  ingest_worker.py ingest-worker — OCR, Markdown (CPU/GPU-heavy)
  llm_worker.py   llm-worker    — Cleanup, Extract, Entity-graph, Contradiction, Digest
  code_worker.py  code-worker   — Segment, Document-map (fast, cheap)

The Command pattern keeps every step independently deployable, so the split is just a
matter of which step names each worker accepts.
"""
