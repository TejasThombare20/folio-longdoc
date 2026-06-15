"""StepController — the worker callback target (Cloud Tasks / Celery → run a step).

Thin by design: it just invokes the idempotent runner. The 200 response acks the task;
a 5xx (raised on an unexpected error) tells the queue to redeliver.
"""

from __future__ import annotations

from fastapi import HTTPException

from app.api.schemas import StepCallbackResponse
from app.pipeline.runner import run_step
from app.pipeline.state import ALL_STEPS

_VALID_STEPS = {s.value for s in ALL_STEPS}


class StepController:
    def run(self, step_name: str, document_id: str) -> StepCallbackResponse:
        if step_name not in _VALID_STEPS:
            raise HTTPException(status_code=400, detail=f"unknown step {step_name!r}")
        try:
            result = run_step(document_id, step_name)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return StepCallbackResponse(document_id=document_id, step_name=step_name, result=result)
