"""LLMCallRepository — append-only audit log for ``llm_calls``. Data access only.

Per §15.3 each request/response body is stored inline as jsonb but capped at
``Settings.llm_call_max_body_bytes`` (~50 KB): oversized bodies are replaced by a
truncation marker that keeps a preview. Token counts live in their own columns and are
never truncated.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Optional, Union

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import LLMCall

UUIDish = Union[str, uuid.UUID]


def _as_uuid(value: Optional[UUIDish]) -> Optional[uuid.UUID]:
    if value is None:
        return None
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def cap_body(obj: Any, max_bytes: int) -> Any:
    """Return ``obj`` unchanged if its JSON fits, else a truncation marker (§15.3)."""
    if obj is None:
        return None
    try:
        encoded = json.dumps(obj, default=str)
    except (TypeError, ValueError):
        encoded = str(obj)
        obj = encoded
    if len(encoded.encode("utf-8")) <= max_bytes:
        return obj
    return {
        "_truncated": True,
        "_original_bytes": len(encoded.encode("utf-8")),
        "preview": encoded[:max_bytes],
    }


class LLMCallRepository:
    def __init__(self, session: Session):
        self._session = session

    def record(
        self,
        *,
        document_id: Optional[UUIDish] = None,
        step_name: Optional[str] = None,
        agent: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        request: Optional[dict[str, Any]] = None,
        response: Optional[dict[str, Any]] = None,
        prompt_tokens: Optional[int] = None,
        completion_tokens: Optional[int] = None,
        total_tokens: Optional[int] = None,
        latency_ms: Optional[int] = None,
        api_key_index: Optional[int] = None,
        status: str = "ok",
        error: Optional[str] = None,
    ) -> LLMCall:
        cap = get_settings().llm_call_max_body_bytes
        call = LLMCall(
            document_id=_as_uuid(document_id),
            step_name=step_name,
            agent=agent,
            provider=provider,
            model=model,
            request=cap_body(request, cap),
            response=cap_body(response, cap),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            api_key_index=api_key_index,
            status=status,
            error=error,
        )
        self._session.add(call)
        self._session.flush()
        return call

    def total_tokens_for_document(self, document_id: UUIDish) -> int:
        from sqlalchemy import func, select

        stmt = select(func.coalesce(func.sum(LLMCall.total_tokens), 0)).where(
            LLMCall.document_id == _as_uuid(document_id)
        )
        return int(self._session.scalar(stmt) or 0)
