"""ContradictionService — read access to a document's contradiction report.

The report is computed once during ingestion (the contradiction step: candidate pool →
Judge → Report Agent) and stored in ``pipeline_steps.output``. This service just serves
the stored result for a GET endpoint; the heavy lifting already happened offline.
"""

from __future__ import annotations

import uuid
from typing import Optional, Union

from sqlalchemy.orm import Session

from app.repositories import PipelineStepRepository

UUIDish = Union[str, uuid.UUID]


class ContradictionService:
    def __init__(self, session: Session):
        self._steps = PipelineStepRepository(session)

    def get_report(self, document_id: UUIDish) -> Optional[dict]:
        did = document_id if isinstance(document_id, uuid.UUID) else uuid.UUID(str(document_id))
        row = self._steps.get(did, "contradiction")
        if row is None or not row.output:
            return None
        return row.output.get("report")
