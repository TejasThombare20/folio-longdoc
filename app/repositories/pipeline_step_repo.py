"""PipelineStepRepository — CRUD for ``pipeline_steps``. Data access only.

Holds both progress (status/attempt/metrics) and the step's actual output (jsonb).
Lifecycle setters (mark_running/done/failed) persist the row's state + timestamps;
the *decision* of when to call them (and transition validation) lives in services.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional, Union

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import PipelineStep

UUIDish = Union[str, uuid.UUID]


def _as_uuid(value: UUIDish) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PipelineStepRepository:
    def __init__(self, session: Session):
        self._session = session

    def seed(self, document_id: UUIDish, step_names: list[str]) -> list[PipelineStep]:
        """Create a pending row per step name (idempotent — skips existing)."""
        did = _as_uuid(document_id)
        existing = {s.step_name for s in self.list_for_document(did)}
        created = []
        for name in step_names:
            if name in existing:
                continue
            step = PipelineStep(document_id=did, step_name=name, status="pending")
            self._session.add(step)
            created.append(step)
        self._session.flush()
        return created

    def get(self, document_id: UUIDish, step_name: str) -> Optional[PipelineStep]:
        stmt = select(PipelineStep).where(
            PipelineStep.document_id == _as_uuid(document_id),
            PipelineStep.step_name == step_name,
        )
        return self._session.scalars(stmt).first()

    def list_for_document(self, document_id: UUIDish) -> list[PipelineStep]:
        stmt = (
            select(PipelineStep)
            .where(PipelineStep.document_id == _as_uuid(document_id))
            .order_by(PipelineStep.created_at)
        )
        return list(self._session.scalars(stmt))

    def status_map(self, document_id: UUIDish) -> dict[str, str]:
        return {s.step_name: s.status for s in self.list_for_document(document_id)}

    # --- lifecycle setters (persistence of step state) ---

    def mark_running(self, step: PipelineStep) -> PipelineStep:
        step.status = "running"
        step.attempt = (step.attempt or 0) + 1
        step.started_at = _now()
        step.error = None
        self._session.flush()
        return step

    def mark_done(
        self,
        step: PipelineStep,
        *,
        output: Optional[dict[str, Any]] = None,
        metrics: Optional[dict[str, Any]] = None,
    ) -> PipelineStep:
        step.status = "done"
        if output is not None:
            step.output = output
        if metrics is not None:
            step.metrics = metrics
        step.finished_at = _now()
        step.error = None
        self._session.flush()
        return step

    def mark_failed(self, step: PipelineStep, error: str) -> PipelineStep:
        step.status = "failed"
        step.error = error[:5000] if error else error
        step.finished_at = _now()
        self._session.flush()
        return step

    def set_metrics(self, step: PipelineStep, metrics: dict[str, Any]) -> PipelineStep:
        step.metrics = metrics
        self._session.flush()
        return step

    def set_output(self, step: PipelineStep, output: dict[str, Any]) -> PipelineStep:
        step.output = output
        self._session.flush()
        return step
