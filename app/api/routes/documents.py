"""Document routes — upload, get/status, contradiction report."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from app.api.controllers import DocumentController
from app.api.deps import get_document_controller
from app.api.schemas import (
    DocumentCreatedResponse,
    DocumentStatusResponse,
    DocumentSummary,
    StepOutputResponse,
)

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=DocumentCreatedResponse, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    controller: DocumentController = Depends(get_document_controller),
) -> DocumentCreatedResponse:
    data = await file.read()
    return controller.create(filename=file.filename or "document.pdf", data=data)


@router.get("", response_model=list[DocumentSummary])
def list_documents(
    controller: DocumentController = Depends(get_document_controller),
) -> list[DocumentSummary]:
    return controller.list()


@router.get("/{document_id}/steps/{step_name}", response_model=StepOutputResponse)
def get_step_output(
    document_id: str,
    step_name: str,
    controller: DocumentController = Depends(get_document_controller),
) -> StepOutputResponse:
    return controller.get_step_output(document_id, step_name)


@router.get("/{document_id}", response_model=DocumentStatusResponse)
def get_document(
    document_id: str,
    controller: DocumentController = Depends(get_document_controller),
) -> DocumentStatusResponse:
    return controller.get_status(document_id)


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
def get_status(
    document_id: str,
    controller: DocumentController = Depends(get_document_controller),
) -> DocumentStatusResponse:
    return controller.get_status(document_id)


@router.get("/{document_id}/contradictions")
def get_contradictions(
    document_id: str,
    controller: DocumentController = Depends(get_document_controller),
) -> dict:
    return controller.get_contradictions(document_id)
