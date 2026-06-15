"""ingest-worker — CPU/GPU-heavy, slow: OCR + Markdown (Marker).

Run: .venv/bin/uvicorn workers.ingest_worker:app --port 8002
"""

from __future__ import annotations

from workers._worker_app import make_worker_app

app = make_worker_app("ingest-worker", steps={"ocr", "markdown"})
