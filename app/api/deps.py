"""FastAPI dependencies — controller providers + a request-scoped DB session.

Controllers are stateless (they open their own transactional units of work per
operation), so the providers just construct them. ``get_session`` is offered for
endpoints that want a plain read session.
"""

from __future__ import annotations

from typing import Iterator

from sqlalchemy.orm import Session

from app.api.controllers import DocumentController, QueryController, StepController
from app.db.engine import session_scope


def get_session() -> Iterator[Session]:
    with session_scope() as session:
        yield session


def get_document_controller() -> DocumentController:
    return DocumentController()


def get_query_controller() -> QueryController:
    return QueryController()


def get_step_controller() -> StepController:
    return StepController()
