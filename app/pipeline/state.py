"""State machines + the pipeline step DAG (State pattern).

Two explicit state machines guard against illegal jumps:
  - ``DocumentStatus``: uploaded -> processing -> ingested  (any -> failed; retry from failed)
  - ``StepStatus``:     pending  -> running   -> done       (running -> failed; retry from failed)

The step DAG is a linear ingestion backbone (ocr → cleanup → markdown → segment →
extract → entity_graph) followed by three independent leaves that each depend only on
``entity_graph`` and may run in parallel (contradiction ‖ digest ‖ document_map).
"""

from __future__ import annotations

from enum import Enum


class DocumentStatus(str, Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    INGESTED = "ingested"
    FAILED = "failed"


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class StepName(str, Enum):
    OCR = "ocr"
    CLEANUP = "cleanup"
    MARKDOWN = "markdown"
    SEGMENT = "segment"
    EXTRACT = "extract"
    ENTITY_GRAPH = "entity_graph"
    CONTRADICTION = "contradiction"
    DIGEST = "digest"
    DOCUMENT_MAP = "document_map"


# Ordered list of every step, used to seed pipeline_steps rows.
ALL_STEPS: tuple[StepName, ...] = (
    StepName.OCR,
    StepName.CLEANUP,
    StepName.MARKDOWN,
    StepName.SEGMENT,
    StepName.EXTRACT,
    StepName.ENTITY_GRAPH,
    StepName.CONTRADICTION,
    StepName.DIGEST,
    StepName.DOCUMENT_MAP,
)

# DAG: each step's upstream dependencies. A step is eligible once all deps are done.
STEP_DEPENDENCIES: dict[StepName, tuple[StepName, ...]] = {
    StepName.OCR: (),
    StepName.CLEANUP: (StepName.OCR,),
    StepName.MARKDOWN: (StepName.CLEANUP,),
    StepName.SEGMENT: (StepName.MARKDOWN,),
    StepName.EXTRACT: (StepName.SEGMENT,),
    StepName.ENTITY_GRAPH: (StepName.EXTRACT,),
    StepName.CONTRADICTION: (StepName.ENTITY_GRAPH,),
    StepName.DIGEST: (StepName.ENTITY_GRAPH,),
    StepName.DOCUMENT_MAP: (StepName.ENTITY_GRAPH,),
}

FIRST_STEP: StepName = StepName.OCR


# --- transition guards -----------------------------------------------------

class IllegalTransition(RuntimeError):
    """Raised when a state machine is asked to make a disallowed transition."""


_DOC_TRANSITIONS: dict[DocumentStatus, set[DocumentStatus]] = {
    DocumentStatus.UPLOADED: {DocumentStatus.PROCESSING, DocumentStatus.FAILED},
    DocumentStatus.PROCESSING: {DocumentStatus.INGESTED, DocumentStatus.FAILED},
    DocumentStatus.INGESTED: {DocumentStatus.PROCESSING},  # allow reprocess
    DocumentStatus.FAILED: {DocumentStatus.PROCESSING},    # allow retry
}

_STEP_TRANSITIONS: dict[StepStatus, set[StepStatus]] = {
    StepStatus.PENDING: {StepStatus.RUNNING, StepStatus.FAILED},
    StepStatus.RUNNING: {StepStatus.DONE, StepStatus.FAILED},
    StepStatus.DONE: {StepStatus.RUNNING},     # allow re-run
    StepStatus.FAILED: {StepStatus.RUNNING},   # allow retry
}


def assert_document_transition(current: DocumentStatus, target: DocumentStatus) -> None:
    if current == target:
        return
    if target not in _DOC_TRANSITIONS.get(current, set()):
        raise IllegalTransition(f"document: {current.value} -> {target.value} is not allowed")


def assert_step_transition(current: StepStatus, target: StepStatus) -> None:
    if current == target:
        return
    if target not in _STEP_TRANSITIONS.get(current, set()):
        raise IllegalTransition(f"step: {current.value} -> {target.value} is not allowed")


# --- DAG helpers -----------------------------------------------------------

def next_steps(done: set[StepName]) -> list[StepName]:
    """Steps whose dependencies are all satisfied and which aren't done yet."""
    eligible = []
    for step in ALL_STEPS:
        if step in done:
            continue
        if all(dep in done for dep in STEP_DEPENDENCIES[step]):
            eligible.append(step)
    return eligible


def all_done(done: set[StepName]) -> bool:
    return set(ALL_STEPS).issubset(done)
