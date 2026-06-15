"""api-gateway — public, low-latency: upload, status, query.

Run: .venv/bin/uvicorn workers.api:app --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI

from app.api.app import _lifespan, add_cors
from app.api.routes import documents, query

app = FastAPI(title="Folio api-gateway", version="1.0.0", lifespan=_lifespan)
add_cors(app)


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok", "service": "api-gateway"}


app.include_router(documents.router)
app.include_router(query.router)
