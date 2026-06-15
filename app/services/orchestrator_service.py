"""OrchestratorService — owns the pipeline state machine; enqueues the next step(s).

Postgres is the source of truth for STATE; the queue only TRIGGERS work. This service
decides, from the persisted step statuses, which step(s) become eligible — it does NOT
execute steps (that's the pipeline runner / workers).

  - ``start``: document → processing, enqueue the first step.
  - ``on_step_done``: recompute the DAG frontier; enqueue newly-eligible pending steps;
    when every step is done, document → ingested.
  - ``on_step_failed``: document → failed (record the error).

Enqueue-after-commit: enqueues are COLLECTED during a method and only dispatched by
``flush()`` — which the caller invokes AFTER committing the transaction. This guarantees
we never trigger work for a state that didn't persist (and lets the synchronous inline
backend recurse safely without clobbering state via a stale session).
"""

from __future__ import annotations

import uuid
from typing import Optional, Union

from sqlalchemy.orm import Session

from app.pipeline.state import (
    ALL_STEPS,
    FIRST_STEP,
    DocumentStatus,
    StepName,
    all_done,
    assert_document_transition,
    next_steps,
)
from app.queue import QueueBackend, get_queue
from app.repositories import DocumentRepository, PipelineStepRepository

UUIDish = Union[str, uuid.UUID]
_STEP_VALUES = {s.value for s in ALL_STEPS}


class OrchestratorService:
    def __init__(self, session: Session, queue: Optional[QueueBackend] = None):
        self._session = session
        self._docs = DocumentRepository(session)
        self._steps = PipelineStepRepository(session)
        self._queue = queue or get_queue()
        self._pending: list[tuple[str, str]] = []

    def start(self, document_id: UUIDish) -> None:
        doc = self._docs.get(document_id)
        if doc is None:
            raise LookupError(f"document {document_id} not found")
        assert_document_transition(DocumentStatus(doc.status), DocumentStatus.PROCESSING)
        self._docs.set_status(
            doc, DocumentStatus.PROCESSING.value, current_step=FIRST_STEP.value, error=""
        )
        self._enqueue(document_id, FIRST_STEP)

    def on_step_done(self, document_id: UUIDish, step_name: str) -> None:
        status_map = self._steps.status_map(document_id)
        done = {
            StepName(name)
            for name, status in status_map.items()
            if status == "done" and name in _STEP_VALUES
        }

        if all_done(done):
            doc = self._docs.get(document_id)
            if doc is not None:
                assert_document_transition(DocumentStatus(doc.status), DocumentStatus.INGESTED)
                self._docs.set_status(doc, DocumentStatus.INGESTED.value, current_step="", error="")
            return

        # Enqueue every newly-eligible step still pending (avoids double-dispatch of
        # steps already running/done). The three terminal steps fan out here.
        for step in next_steps(done):
            if status_map.get(step.value) == "pending":
                doc = self._docs.get(document_id)
                if doc is not None:
                    self._docs.set_status(doc, doc.status, current_step=step.value)
                self._enqueue(document_id, step)

    def on_step_failed(self, document_id: UUIDish, step_name: str, error: str) -> None:
        doc = self._docs.get(document_id)
        if doc is None:
            return
        assert_document_transition(DocumentStatus(doc.status), DocumentStatus.FAILED)
        self._docs.set_status(doc, DocumentStatus.FAILED.value, current_step=step_name, error=error)

    # --- enqueue-after-commit --------------------------------------------

    def _enqueue(self, document_id: UUIDish, step: StepName) -> None:
        self._pending.append((str(document_id), step.value))

    def flush(self) -> None:
        """Dispatch collected enqueues. Call AFTER committing the transaction."""
        pending, self._pending = self._pending, []
        for document_id, step_name in pending:
            self._queue.enqueue_step(document_id, step_name)
