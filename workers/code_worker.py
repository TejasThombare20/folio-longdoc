"""code-worker — fast, cheap, pure-code steps: Segmenter + Document-map.

Run: .venv/bin/uvicorn workers.code_worker:app --port 8004
"""

from __future__ import annotations

from workers._worker_app import make_worker_app

app = make_worker_app("code-worker", steps={"segment", "document_map"})
