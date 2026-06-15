"""Query route — POST a question against an ingested document."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.controllers import QueryController
from app.api.deps import get_query_controller
from app.api.schemas import QueryRequest, QueryResponse

router = APIRouter(prefix="/documents", tags=["query"])


@router.post("/{document_id}/query", response_model=QueryResponse)
def query_document(
    document_id: str,
    body: QueryRequest,
    controller: QueryController = Depends(get_query_controller),
) -> QueryResponse:
    return controller.query(document_id, body.query)
