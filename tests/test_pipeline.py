"""Phase 3 — pipeline Command framework, runner, inline cascade, logging, real steps.

Fully offline: the end-to-end cascade uses fake steps (so it needs no LLM), while the
real SegmentStep and the LoggingLLMProvider are exercised directly.
"""

from __future__ import annotations

import pytest

from app.db.engine import session_scope
from app.pipeline.base import StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.runner import run_step
from app.pipeline.state import ALL_STEPS
from app.pipeline.steps.segment_step import SegmentStep
from app.repositories import PipelineStepRepository
from app.services import DocumentService, OrchestratorService


class FakeStep:
    """A trivial step: records its name as output. No LLM, no IO."""

    def __init__(self, name: str):
        self._name = name

    def execute(self, ctx: PipelineContext) -> StepResult:
        return StepResult(output={"step": ctx.step_name}, metrics={"ok": 1})


def _create_doc() -> str:
    with session_scope() as s:
        doc = DocumentService(s).create_document(filename="report.pdf", data=b"%PDF-1.7")
        return str(doc.id)


def test_inline_cascade_runs_whole_pipeline(env, monkeypatch):
    monkeypatch.setattr("app.pipeline.runner.get_step", lambda name: FakeStep(name))
    did = _create_doc()

    # start() seeds the first enqueue; flush() (after commit) drives the inline cascade
    # through every step to completion.
    with session_scope() as s:
        orch = OrchestratorService(s)
        orch.start(did)
    orch.flush()

    with session_scope() as s:
        status = DocumentService(s).get_status(did)
    assert status["status"] == "ingested"
    assert {st["step_name"] for st in status["steps"]} == {s.value for s in ALL_STEPS}
    assert all(st["status"] == "done" for st in status["steps"])


def test_step_is_idempotent(env, monkeypatch):
    monkeypatch.setattr("app.pipeline.runner.get_step", lambda name: FakeStep(name))
    did = _create_doc()
    with session_scope() as s:
        orch = OrchestratorService(s)
        orch.start(did)
    orch.flush()  # cascade completes every step

    # Re-delivering a completed step is a no-op (queue is at-least-once).
    assert run_step(did, "ocr") == "skipped"
    assert run_step(did, "document_map") == "skipped"


def test_failed_step_marks_document_failed(env, monkeypatch):
    class Boom:
        def execute(self, ctx):
            raise RuntimeError("kaboom")

    monkeypatch.setattr("app.pipeline.runner.get_step", lambda name: Boom())
    did = _create_doc()

    assert run_step(did, "ocr") == "failed"
    with session_scope() as s:
        status = DocumentService(s).get_status(did)
    assert status["status"] == "failed"
    ocr = next(st for st in status["steps"] if st["step_name"] == "ocr")
    assert ocr["status"] == "failed" and "kaboom" in (ocr["error"] or "")


MARKDOWN = """# Introduction

This is the introduction section of the annual report and it describes the overall
business of the organisation in enough detail to clear the tiny-section threshold so
the segmenter keeps it as its own section. _page_1_Figure_1.jpeg

## Financial Highlights

The financial highlights section reports the key figures for the year including
revenue, profit, and capital ratios, again with enough text to be a real section in
its own right rather than being merged into a neighbour. _page_2_Figure_2.jpeg
"""


def test_segment_step_produces_sections_with_pages(env):
    did = _create_doc()
    with session_scope() as s:
        steps = PipelineStepRepository(s)
        steps.mark_done(steps.get(did, "markdown"), output={"markdown": MARKDOWN})
        s.commit()
        ctx = PipelineContext(document_id=__import__("uuid").UUID(did), step_name="segment", session=s)
        result = SegmentStep().execute(ctx)

    sections = result.output["sections"]
    headings = [s["heading"] for s in sections]
    assert "Introduction" in headings and "Financial Highlights" in headings
    # page provenance recovered from _page_N_ markers
    assert any(s["pages"] for s in sections)


def test_logging_provider_records_calls(env):
    from app.llm.base import ToolCall
    from app.llm.logging_provider import LoggingLLMProvider
    from app.repositories.llm_call_repo import LLMCallRepository

    class StubProvider:
        last_usage = type("U", (), {"prompt_tokens": 10, "completion_tokens": 5,
                                    "total_tokens": 15, "latency_ms": 42,
                                    "api_key_index": 0, "model": "stub"})()

        def complete(self, prompt, **kw):
            return "hello"

        def call_tool(self, prompt, **kw):
            return ToolCall(name="extract", arguments={"x": 1})

    did = _create_doc()
    with session_scope() as s:
        import uuid

        repo = LLMCallRepository(s)
        provider = LoggingLLMProvider(
            StubProvider(), repo, document_id=uuid.UUID(did),
            step_name="extract", agent="local_agent", provider_name="stub",
        )
        provider.complete("hi", system="sys")
        provider.call_tool("hi", tools=[{"function": {"name": "extract"}}], tool_choice="extract")
        s.commit()
        assert repo.total_tokens_for_document(did) == 30  # 15 + 15
