"""FastAPI application factory.

Wires the routers (documents, query, internal) and, for the zero-setup sqlite dev
default, creates tables on startup. In production (Postgres) the schema is owned by
Alembic, so table creation is skipped.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import documents, internal, query
from app.config import get_settings
from app.db.engine import init_db


@asynccontextmanager
async def _lifespan(app: FastAPI):
    if get_settings().database_url.startswith("sqlite"):
        init_db()  # dev convenience; prod uses Alembic migrations
    yield


def add_cors(app: FastAPI) -> None:
    """Allow the React dev server (and any configured origins) to call the API."""
    origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )


def create_app() -> FastAPI:
    app = FastAPI(
        title="Folio — Document Intelligence",
        version="1.0.0",
        summary="Ingest a long scanned document; answer summary/comparison/extraction/contradiction queries.",
        lifespan=_lifespan,
    )

    add_cors(app)

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(documents.router)
    app.include_router(query.router)
    app.include_router(internal.router)
    return app


app = create_app()
