"""DocumentController — upload, status, and contradiction-report endpoints' logic."""

from __future__ import annotations

from typing import Optional

from fastapi import HTTPException

from app.api.schemas import (
    DocumentCreatedResponse,
    DocumentStatusResponse,
    DocumentSummary,
    StepOutputResponse,
)
from app.db.engine import session_scope
from app.services import ContradictionService, DocumentService, OrchestratorService
from app.services.document_service import DocumentNotFound


class DocumentController:
    def create(self, *, filename: str, data: bytes, user_id: Optional[str] = None) -> DocumentCreatedResponse:
        if not data:
            raise HTTPException(status_code=400, detail="empty upload")
        # 1) Persist the document + raw PDF + seed steps (committed).
        with session_scope() as session:
            doc = DocumentService(session).create_document(
                filename=filename or "document.pdf", data=data, user_id=user_id
            )
            resp = DocumentCreatedResponse(id=str(doc.id), filename=doc.filename, status=doc.status)

        # 2) Kick off the pipeline: processing + enqueue first step (enqueue AFTER commit).
        with session_scope() as session:
            orch = OrchestratorService(session)
            orch.start(resp.id)
        orch.flush()
        return resp

    def list(self) -> list[DocumentSummary]:
        with session_scope() as session:
            data = DocumentService(session).list_documents()
        return [DocumentSummary(**d) for d in data]

    def get_step_output(self, document_id: str, step_name: str) -> StepOutputResponse:
        with session_scope() as session:
            try:
                data = DocumentService(session).get_step(document_id, step_name)
            except (DocumentNotFound, LookupError, ValueError):
                raise HTTPException(status_code=404, detail="document or step not found")
        return StepOutputResponse(**data)

    def get_status(self, document_id: str) -> DocumentStatusResponse:
        with session_scope() as session:
            try:
                data = DocumentService(session).get_status(document_id)
            except (DocumentNotFound, LookupError, ValueError):
                raise HTTPException(status_code=404, detail="document not found")
        return DocumentStatusResponse(**data)

    def get_contradictions(self, document_id: str) -> dict:
        with session_scope() as session:
            try:
                report = ContradictionService(session).get_report(document_id)
            except ValueError:
                raise HTTPException(status_code=404, detail="document not found")
        if report is None:
            raise HTTPException(status_code=404, detail="no contradiction report (not ingested yet?)")
        return report
