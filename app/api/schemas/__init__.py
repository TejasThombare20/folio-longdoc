"""API DTOs (Pydantic request/response schemas).

These are the HTTP boundary's data shapes — distinct from the domain dataclasses in
``app/models``. Controllers map between the two.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class DocumentCreatedResponse(BaseModel):
    id: str
    filename: str
    status: str


class DocumentSummary(BaseModel):
    id: str
    filename: str
    status: str
    current_step: Optional[str] = None
    page_count: Optional[int] = None
    created_at: Optional[str] = None


class StepOutputResponse(BaseModel):
    step_name: str
    status: str
    metrics: Optional[dict[str, Any]] = None
    output: Optional[dict[str, Any]] = None
    error: Optional[str] = None


class StepStatusResponse(BaseModel):
    step_name: str
    status: str
    attempt: int
    metrics: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


class DocumentStatusResponse(BaseModel):
    document_id: str
    filename: str
    status: str
    current_step: Optional[str] = None
    page_count: Optional[int] = None
    error: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    steps: list[StepStatusResponse] = Field(default_factory=list)


class QueryRequest(BaseModel):
    query: str = Field(min_length=1, description="The natural-language question.")


class QueryResponse(BaseModel):
    query: str
    route: str
    answer: str
    citations: list[str] = Field(default_factory=list)
    reasoning: Optional[str] = None
    contradiction_report: Optional[dict[str, Any]] = None


class StepCallbackRequest(BaseModel):
    document_id: str


class StepCallbackResponse(BaseModel):
    document_id: str
    step_name: str
    result: str  # done | failed | skipped
