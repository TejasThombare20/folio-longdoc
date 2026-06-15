"""SQLAlchemy ORM models — the 3 Postgres tables (§9 of the integration plan).

Postgres-first: structured/text step output lives directly in ``pipeline_steps.output``
(jsonb); only the raw PDF binary goes to object storage. Types are written to map to
JSONB / native UUID on Postgres while still working on sqlite (the zero-setup dev/test
default), so the same models run everywhere.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# jsonb on Postgres, plain JSON elsewhere (sqlite) — one type, both dialects.
JsonType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class Document(Base):
    """State-machine root: one row per uploaded document."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    gcs_pdf_uri: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # raw PDF location
    status: Mapped[str] = mapped_column(Text, nullable=False, default="uploaded")
    current_step: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    page_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)  # reserved
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    steps: Mapped[list["PipelineStep"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="PipelineStep.created_at"
    )

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<Document {self.id} {self.filename!r} status={self.status}>"


class PipelineStep(Base):
    """Progress tracker AND the actual step data (output jsonb)."""

    __tablename__ = "pipeline_steps"
    __table_args__ = (UniqueConstraint("document_id", "step_name", name="uq_step_per_document"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    step_name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output: Mapped[Optional[dict[str, Any]]] = mapped_column(JsonType, nullable=True)
    metrics: Mapped[Optional[dict[str, Any]]] = mapped_column(JsonType, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    document: Mapped["Document"] = relationship(back_populates="steps")

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<PipelineStep {self.step_name} doc={self.document_id} status={self.status}>"


class LLMCall(Base):
    """Every agent call's input/output — audit trail + cost accounting."""

    __tablename__ = "llm_calls"
    __table_args__ = (
        Index("ix_llm_calls_document_id", "document_id"),
        Index("ix_llm_calls_step_name", "step_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=True
    )
    step_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    agent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    provider: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    request: Mapped[Optional[dict[str, Any]]] = mapped_column(JsonType, nullable=True)
    response: Mapped[Optional[dict[str, Any]]] = mapped_column(JsonType, nullable=True)
    prompt_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    api_key_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<LLMCall {self.agent} model={self.model} tokens={self.total_tokens}>"
