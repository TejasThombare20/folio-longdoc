"""Shared builder for a step-worker FastAPI app.

A worker exposes the internal callback (``POST /internal/steps/{step}``) but only
accepts the step names in its assigned profile — Cloud Tasks routes each step to the
right worker URL. Passing ``steps=None`` accepts every step (the combined coordinator).
"""

from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, HTTPException

from app.api.app import _lifespan
from app.api.controllers import StepController
from app.api.schemas import StepCallbackRequest, StepCallbackResponse
from app.pipeline.state import ALL_STEPS

_ALL = {s.value for s in ALL_STEPS}


def make_worker_app(service_name: str, steps: Optional[set[str]] = None) -> FastAPI:
    allowed = set(steps) if steps else set(_ALL)
    app = FastAPI(title=f"Folio {service_name}", lifespan=_lifespan)

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok", "service": service_name, "steps": sorted(allowed)}

    @app.post("/internal/steps/{step_name}", response_model=StepCallbackResponse, tags=["internal"])
    def run_step_callback(step_name: str, body: StepCallbackRequest) -> StepCallbackResponse:
        if step_name not in allowed:
            raise HTTPException(
                status_code=409,
                detail=f"{service_name} does not handle step {step_name!r}",
            )
        return StepController().run(step_name, body.document_id)

    return app
