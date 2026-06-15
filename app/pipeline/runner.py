"""Step runner — the unit a worker executes for one (document, step).

Responsibilities (idempotent, at-least-once safe):
  1. Skip if the step is already ``done`` (queue is at-least-once).
  2. Run the step's Command inside one transaction: mark running → execute → mark done
     with output+metrics. If it raises, the transaction rolls back and the step is
     marked ``failed`` in a fresh transaction.
  3. On success, advance the state machine (commit) then dispatch the next step(s)
     AFTER the commit, so the inline backend can recurse without clobbering state.

This same function backs every queue backend: the inline queue calls it directly; the
Cloud Tasks / Celery worker endpoints call it on delivery.
"""

from __future__ import annotations

import logging
import uuid
from typing import Union

from app.db.engine import session_scope
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepStatus, assert_step_transition
from app.pipeline.steps import get_step
from app.repositories import PipelineStepRepository

log = logging.getLogger(__name__)

UUIDish = Union[str, uuid.UUID]


def _as_uuid(value: UUIDish) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def run_step(document_id: UUIDish, step_name: str) -> str:
    """Run one step. Returns 'done' | 'failed' | 'skipped'."""
    did = _as_uuid(document_id)

    with session_scope() as s:
        row = PipelineStepRepository(s).get(did, step_name)
        if row is None:
            raise LookupError(f"no step {step_name!r} seeded for document {did}")
        if row.status == StepStatus.DONE.value:
            return "skipped"

    try:
        _execute(did, step_name)
    except Exception as exc:  # noqa: BLE001 - record + propagate via state machine
        log.exception("step %s failed for document %s", step_name, did)
        _fail(did, step_name, exc)
        return "failed"

    _advance(did, step_name)
    return "done"


def _execute(did: uuid.UUID, step_name: str) -> None:
    with session_scope() as s:
        steps = PipelineStepRepository(s)
        row = steps.get(did, step_name)
        assert_step_transition(StepStatus(row.status), StepStatus.RUNNING)
        steps.mark_running(row)
    # mark_running committed in its own txn → the UI sees 'running' during long steps

    with session_scope() as s:
        steps = PipelineStepRepository(s)
        row = steps.get(did, step_name)
        ctx = PipelineContext(document_id=did, step_name=step_name, session=s)
        result = get_step(step_name).execute(ctx)
        steps.mark_done(row, output=result.output, metrics=result.metrics)
    # committed on scope exit


def _fail(did: uuid.UUID, step_name: str, exc: Exception) -> None:
    from app.services.orchestrator_service import OrchestratorService

    error = repr(exc)
    with session_scope() as s:
        steps = PipelineStepRepository(s)
        row = steps.get(did, step_name)
        if row is not None:
            steps.mark_failed(row, error)
        OrchestratorService(s).on_step_failed(did, step_name, error)


def _advance(did: uuid.UUID, step_name: str) -> None:
    from app.services.orchestrator_service import OrchestratorService

    with session_scope() as s:
        orch = OrchestratorService(s)
        orch.on_step_done(did, step_name)
    # state committed; now trigger next step(s) — inline backend recurses here safely
    orch.flush()
