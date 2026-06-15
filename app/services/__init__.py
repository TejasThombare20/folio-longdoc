"""Services — business logic / use-case orchestration.

Services call agents, other services, and repositories; they own the unit of work's
intent (which repo methods to call, in what order, with transition validation). They
never touch SQL directly (that's the repositories) and never deal with HTTP (that's the
controllers).
"""

from app.services.contradiction_service import ContradictionService
from app.services.document_service import DocumentService
from app.services.orchestrator_service import OrchestratorService
from app.services.query_service import QueryService

__all__ = [
    "DocumentService",
    "OrchestratorService",
    "QueryService",
    "ContradictionService",
]
