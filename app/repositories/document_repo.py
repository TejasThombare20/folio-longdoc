"""DocumentRepository — CRUD for the ``documents`` table. Data access only."""

from __future__ import annotations

import uuid
from typing import Optional, Union

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document

UUIDish = Union[str, uuid.UUID]


def _as_uuid(value: UUIDish) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


class DocumentRepository:
    def __init__(self, session: Session):
        self._session = session

    def create(
        self,
        *,
        filename: str,
        gcs_pdf_uri: Optional[str] = None,
        user_id: Optional[UUIDish] = None,
        page_count: Optional[int] = None,
        status: str = "uploaded",
    ) -> Document:
        doc = Document(
            filename=filename,
            gcs_pdf_uri=gcs_pdf_uri,
            user_id=_as_uuid(user_id) if user_id else None,
            page_count=page_count,
            status=status,
        )
        self._session.add(doc)
        self._session.flush()  # assign id without committing
        return doc

    def get(self, document_id: UUIDish) -> Optional[Document]:
        return self._session.get(Document, _as_uuid(document_id))

    def list(self, *, user_id: Optional[UUIDish] = None, limit: int = 100) -> list[Document]:
        stmt = select(Document).order_by(Document.created_at.desc()).limit(limit)
        if user_id is not None:
            stmt = stmt.where(Document.user_id == _as_uuid(user_id))
        return list(self._session.scalars(stmt))

    def set_status(
        self,
        document: Document,
        status: str,
        *,
        current_step: Optional[str] = None,
        error: Optional[str] = None,
    ) -> Document:
        document.status = status
        if current_step is not None:
            document.current_step = current_step
        if error is not None:
            document.error = error
        self._session.flush()
        return document

    def set_pdf_uri(self, document: Document, uri: str) -> Document:
        document.gcs_pdf_uri = uri
        self._session.flush()
        return document

    def set_page_count(self, document: Document, page_count: int) -> Document:
        document.page_count = page_count
        self._session.flush()
        return document
