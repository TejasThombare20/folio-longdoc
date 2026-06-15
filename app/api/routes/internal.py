"""Internal routes — worker callback targets (the queue POSTs here to run a step)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.controllers import StepController
from app.api.deps import get_step_controller
from app.api.schemas import StepCallbackRequest, StepCallbackResponse

router = APIRouter(prefix="/internal", tags=["internal"])


@router.post("/steps/{step_name}", response_model=StepCallbackResponse)
def run_step_callback(
    step_name: str,
    body: StepCallbackRequest,
    controller: StepController = Depends(get_step_controller),
) -> StepCallbackResponse:
    return controller.run(step_name, body.document_id)
