"""PipelineContext — everything a step needs to run, in one object.

A step reads its upstream step(s)' output from Postgres via ``require_step_output``,
does its work, and returns a ``StepResult`` (the runner persists it). The context also
hands out per-agent logging LLM providers (so every model call is recorded to
``llm_calls`` with the right document/step/agent) and materializes the raw PDF from
object storage when an ingestion step needs a file path.
"""

from __future__ import annotations

import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.llm.base import LLMProvider
from app.llm.factory import get_llm
from app.llm.logging_provider import LoggingLLMProvider
from app.repositories import DocumentRepository, LLMCallRepository, PipelineStepRepository
from app.storage import StorageBackend, get_storage


def pdf_key(document_id) -> str:
    """Object-storage key for a document's raw PDF (kept in sync with DocumentService)."""
    return f"documents/{document_id}/source.pdf"


class PipelineContext:
    def __init__(
        self,
        *,
        document_id: uuid.UUID,
        step_name: str,
        session: Session,
        storage: Optional[StorageBackend] = None,
        llm: Optional[LLMProvider] = None,
    ):
        self.document_id = document_id
        self.step_name = step_name
        self.session = session
        self.settings = get_settings()
        self.storage = storage or get_storage()
        self._llm = llm or get_llm()
        self.documents = DocumentRepository(session)
        self.steps = PipelineStepRepository(session)
        self.llm_calls = LLMCallRepository(session)

    # --- LLM access (logged) ---------------------------------------------

    def agent_llm(self, agent: str) -> LLMProvider:
        """An LLM provider whose every call is logged to llm_calls under ``agent``."""
        return LoggingLLMProvider(
            self._llm,
            self.llm_calls,
            document_id=self.document_id,
            step_name=self.step_name,
            agent=agent,
            provider_name=self.settings.llm_backend,
        )

    # --- upstream outputs -------------------------------------------------

    def get_step_output(self, step_name: str) -> Optional[dict[str, Any]]:
        row = self.steps.get(self.document_id, step_name)
        return row.output if row else None

    def require_step_output(self, step_name: str) -> dict[str, Any]:
        out = self.get_step_output(step_name)
        if out is None:
            raise RuntimeError(
                f"step {self.step_name!r} requires output of {step_name!r}, "
                "which is missing (upstream step not done?)"
            )
        return out

    # --- raw PDF ----------------------------------------------------------

    @contextmanager
    def materialize_pdf(self) -> Iterator[Path]:
        """Fetch the raw PDF from storage into a temp file and yield its path.

        The temp file is named deterministically by document id so Marker's on-disk
        markdown cache (keyed by the PDF stem) survives across retries of the same doc.
        """
        data = self.storage.get(pdf_key(self.document_id))
        path = Path(tempfile.gettempdir()) / f"mae_{self.document_id}.pdf"
        path.write_bytes(data)
        try:
            yield path
        finally:
            path.unlink(missing_ok=True)

    def set_page_count(self, n: int) -> None:
        doc = self.documents.get(self.document_id)
        if doc is not None:
            self.documents.set_page_count(doc, n)

    def checkpoint(self, *, output: Optional[dict] = None, metrics: Optional[dict] = None) -> None:
        """Persist partial progress mid-step and COMMIT (per-unit resumability, §15.4).

        Long steps (extract over 100+ sections) call this after each unit so a crash /
        retry resumes from the last committed output instead of re-doing everything.
        """
        row = self.steps.get(self.document_id, self.step_name)
        if row is None:
            return
        if output is not None:
            row.output = output
        if metrics is not None:
            row.metrics = metrics
        self.session.commit()
