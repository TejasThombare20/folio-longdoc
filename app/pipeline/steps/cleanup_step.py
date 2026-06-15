"""Cleanup step — Command wrapper over the conservative OCR Cleanup Agent.

Consumes the OCR pages; for born-digital pages this is mostly pass-through (the agent
only touches OCR-branch pages). The output is an auditable change log; the canonical
text for downstream segmentation comes from Marker (the markdown step), not from here.
"""

from __future__ import annotations

from app.ingestion.cleanup_agent import CleanupAgent
from app.ingestion.ocr_agent import PageText, TextSource
from app.pipeline.base import PipelineStep, StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName


class CleanupStep(PipelineStep):
    name = StepName.CLEANUP

    def execute(self, ctx: PipelineContext) -> StepResult:
        ocr = ctx.require_step_output(StepName.OCR.value)
        pages = [
            PageText(
                page=p["page"],
                text=p["text"],
                source=TextSource(p["source"]),
                char_count=p["char_count"],
            )
            for p in ocr["pages"]
        ]
        agent = CleanupAgent(llm=ctx.agent_llm("cleanup"), model=ctx.settings.groq_model)

        batches = []
        llm_batches = 0
        total_changes = 0
        for b in agent.clean(pages):
            batches.append(
                {
                    "pages": b.pages,
                    "corrected_text": b.corrected_text,
                    "changes": [
                        {"from": c.from_text, "to": c.to_text, "reason": c.reason}
                        for c in b.changes
                    ],
                    "used_llm": b.used_llm,
                }
            )
            llm_batches += 1 if b.used_llm else 0
            total_changes += len(b.changes)

        return StepResult(
            output={"batches": batches},
            metrics={"batches": len(batches), "llm_batches": llm_batches, "changes": total_changes},
        )
