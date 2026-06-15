"""Phase 2 — state machine + repositories + services (offline, sqlite, fake queue)."""

from __future__ import annotations

import pytest

from app.db.models import Document
from app.pipeline.state import (
    ALL_STEPS,
    DocumentStatus,
    IllegalTransition,
    StepName,
    StepStatus,
    all_done,
    assert_document_transition,
    assert_step_transition,
    next_steps,
)
from app.queue.base import QueueBackend
from app.repositories import PipelineStepRepository
from app.services import DocumentService, OrchestratorService


class FakeQueue(QueueBackend):
    """Records enqueued (document_id, step_name) instead of executing."""

    def __init__(self):
        self.enqueued: list[tuple[str, str]] = []

    def enqueue_step(self, document_id: str, step_name: str) -> None:
        self.enqueued.append((document_id, step_name))


# --- state machine ---------------------------------------------------------

def test_dag_frontier_progression():
    done: set[StepName] = set()
    assert next_steps(done) == [StepName.OCR]

    # linear backbone advances one at a time
    for step in [StepName.OCR, StepName.CLEANUP, StepName.MARKDOWN, StepName.SEGMENT, StepName.EXTRACT]:
        done.add(step)
    assert next_steps(done) == [StepName.ENTITY_GRAPH]

    # after entity_graph the three terminal steps unlock together (parallel)
    done.add(StepName.ENTITY_GRAPH)
    assert set(next_steps(done)) == {StepName.CONTRADICTION, StepName.DIGEST, StepName.DOCUMENT_MAP}

    done |= {StepName.CONTRADICTION, StepName.DIGEST, StepName.DOCUMENT_MAP}
    assert next_steps(done) == []
    assert all_done(done)


def test_transition_guards():
    assert_document_transition(DocumentStatus.UPLOADED, DocumentStatus.PROCESSING)
    with pytest.raises(IllegalTransition):
        assert_document_transition(DocumentStatus.UPLOADED, DocumentStatus.INGESTED)
    assert_step_transition(StepStatus.PENDING, StepStatus.RUNNING)
    with pytest.raises(IllegalTransition):
        assert_step_transition(StepStatus.DONE, StepStatus.PENDING)


# --- services --------------------------------------------------------------

def test_create_document_seeds_steps_and_stores_pdf(session):
    svc = DocumentService(session)
    doc = svc.create_document(filename="report.pdf", data=b"%PDF-1.7 hi")
    session.commit()

    assert doc.gcs_pdf_uri and doc.gcs_pdf_uri.startswith("file://")
    assert svc.get_pdf_bytes(doc.id) == b"%PDF-1.7 hi"

    status = svc.get_status(doc.id)
    assert status["status"] == "uploaded"
    assert len(status["steps"]) == len(ALL_STEPS)
    assert all(s["status"] == "pending" for s in status["steps"])


def test_orchestrator_drives_pipeline_to_ingested(session):
    docs = DocumentService(session)
    doc = docs.create_document(filename="report.pdf", data=b"%PDF")
    session.commit()

    q = FakeQueue()
    orch = OrchestratorService(session, queue=q)
    steps = PipelineStepRepository(session)

    orch.start(doc.id)
    session.commit()
    orch.flush()
    assert docs.get(doc.id).status == DocumentStatus.PROCESSING.value
    assert q.enqueued[-1] == (str(doc.id), StepName.OCR.value)

    # Simulate each step completing; the orchestrator should enqueue the frontier.
    def complete(step: StepName):
        row = steps.get(doc.id, step.value)
        steps.mark_running(row)
        steps.mark_done(row, output={"ok": True})
        session.commit()
        orch.on_step_done(doc.id, step.value)
        session.commit()
        orch.flush()

    for step in [StepName.OCR, StepName.CLEANUP, StepName.MARKDOWN, StepName.SEGMENT, StepName.EXTRACT]:
        complete(step)

    # entity_graph should now be the only thing enqueued after extract
    assert q.enqueued[-1] == (str(doc.id), StepName.ENTITY_GRAPH.value)

    complete(StepName.ENTITY_GRAPH)
    # the three terminal steps fan out
    tail = {s for (_d, s) in q.enqueued[-3:]}
    assert tail == {StepName.CONTRADICTION.value, StepName.DIGEST.value, StepName.DOCUMENT_MAP.value}

    for step in [StepName.CONTRADICTION, StepName.DIGEST, StepName.DOCUMENT_MAP]:
        complete(step)

    assert docs.get(doc.id).status == DocumentStatus.INGESTED.value


def test_orchestrator_marks_failed(session):
    docs = DocumentService(session)
    doc = docs.create_document(filename="report.pdf", data=b"%PDF")
    session.commit()
    orch = OrchestratorService(session, queue=FakeQueue())
    orch.start(doc.id)
    session.commit()
    orch.flush()

    orch.on_step_failed(doc.id, StepName.OCR.value, "boom")
    session.commit()
    reloaded = docs.get(doc.id)
    assert reloaded.status == DocumentStatus.FAILED.value
    assert reloaded.error == "boom"
