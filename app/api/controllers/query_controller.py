"""QueryController — turns a query request into a synthesized, cited answer."""

from __future__ import annotations

from fastapi import HTTPException

from app.api.schemas import QueryResponse
from app.db.engine import session_scope
from app.services import QueryService
from app.services.query_service import DocumentNotReady


class QueryController:
    def query(self, document_id: str, query_text: str) -> QueryResponse:
        with session_scope() as session:
            try:
                result = QueryService(session).answer(document_id, query_text)
            except DocumentNotReady as exc:
                raise HTTPException(status_code=409, detail=str(exc))
            except (LookupError, ValueError):
                raise HTTPException(status_code=404, detail="document not found")

            report = result.report.to_dict() if result.report else None
            return QueryResponse(
                query=result.query,
                route=result.decision.route.value,
                answer=result.answer,
                citations=result.evidence_labels,
                reasoning=result.decision.reasoning,
                contradiction_report=report,
            )
