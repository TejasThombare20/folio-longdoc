"""DocumentService — create/track documents and expose their progress.

Use cases:
  - ``create_document``: persist the row, store the raw PDF binary, seed one
    pending ``pipeline_steps`` row per step. (Triggering the run is the
    OrchestratorService's job — kept separate so this stays single-responsibility.)
  - ``get`` / ``get_status``: read a document and its per-step progress.
  - ``get_pdf_bytes``: fetch the raw PDF from object storage.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional, Union

from sqlalchemy.orm import Session

from app.db.models import Document
from app.pipeline.state import ALL_STEPS
from app.repositories import DocumentRepository, PipelineStepRepository
from app.storage import StorageBackend, get_storage

UUIDish = Union[str, uuid.UUID]


def pdf_key(document_id: UUIDish) -> str:
    """Object-storage key for a document's raw PDF binary."""
    return f"documents/{document_id}/source.pdf"


class DocumentNotFound(LookupError):
    pass


class DocumentService:
    def __init__(self, session: Session, storage: Optional[StorageBackend] = None):
        self._session = session
        self._docs = DocumentRepository(session)
        self._steps = PipelineStepRepository(session)
        self._storage = storage or get_storage()

    def create_document(
        self,
        *,
        filename: str,
        data: bytes,
        user_id: Optional[UUIDish] = None,
        content_type: str = "application/pdf",
    ) -> Document:
        doc = self._docs.create(filename=filename, user_id=user_id)
        uri = self._storage.put(pdf_key(doc.id), data, content_type=content_type)
        self._docs.set_pdf_uri(doc, uri)
        self._steps.seed(doc.id, [s.value for s in ALL_STEPS])
        return doc

    def get(self, document_id: UUIDish) -> Optional[Document]:
        return self._docs.get(document_id)

    def list_documents(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """Summary of every document (most recent first) for the documents list."""
        return [
            {
                "id": str(d.id),
                "filename": d.filename,
                "status": d.status,
                "current_step": d.current_step,
                "page_count": d.page_count,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in self._docs.list(limit=limit)
        ]

    def get_step(self, document_id: UUIDish, step_name: str) -> dict[str, Any]:
        """A single step's status + metrics + actual output (the step's result)."""
        doc = self.get_or_raise(document_id)
        row = self._steps.get(doc.id, step_name)
        if row is None:
            raise DocumentNotFound(f"{document_id}:{step_name}")
        return {
            "step_name": row.step_name,
            "status": row.status,
            "metrics": row.metrics,
            "output": row.output,
            "error": row.error,
        }

    def get_or_raise(self, document_id: UUIDish) -> Document:
        doc = self._docs.get(document_id)
        if doc is None:
            raise DocumentNotFound(str(document_id))
        return doc

    def get_pdf_bytes(self, document_id: UUIDish) -> bytes:
        doc = self.get_or_raise(document_id)
        return self._storage.get(pdf_key(doc.id))

    def get_status(self, document_id: UUIDish) -> dict[str, Any]:
        """Progress view: document status + every step's status/metrics."""
        doc = self.get_or_raise(document_id)
        # Present steps in canonical pipeline order (rows share a created_at, so DB
        # insertion order isn't reliable for display).
        order = {s.value: i for i, s in enumerate(ALL_STEPS)}
        steps = sorted(
            self._steps.list_for_document(doc.id),
            key=lambda s: order.get(s.step_name, len(order)),
        )
        return {
            "document_id": str(doc.id),
            "filename": doc.filename,
            "status": doc.status,
            "current_step": doc.current_step,
            "page_count": doc.page_count,
            "error": doc.error,
            "created_at": doc.created_at.isoformat() if doc.created_at else None,
            "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
            "steps": [
                {
                    "step_name": s.step_name,
                    "status": s.status,
                    "attempt": s.attempt,
                    "metrics": s.metrics,
                    "error": s.error,
                    "started_at": s.started_at.isoformat() if s.started_at else None,
                    "finished_at": s.finished_at.isoformat() if s.finished_at else None,
                }
                for s in steps
            ],
        }
