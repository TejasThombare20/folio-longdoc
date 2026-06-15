"""Segment step — Command wrapper over the markdown Segmenter (pure code).

Splits the markdown into heading-bounded, table-safe, overlap-carrying sections, then
stamps each section's page range from Marker's ``_page_N_`` markers (integration gap #3).
"""

from __future__ import annotations

from app.ingestion.page_provenance import assign_pages
from app.ingestion.segmenter import Segmenter
from app.pipeline.base import PipelineStep, StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName


class SegmentStep(PipelineStep):
    name = StepName.SEGMENT

    def execute(self, ctx: PipelineContext) -> StepResult:
        markdown = ctx.require_step_output(StepName.MARKDOWN.value)["markdown"]
        sections = Segmenter(target_tokens=ctx.settings.target_tokens).segment(markdown)
        stamped = assign_pages(markdown, sections)
        return StepResult(
            output={"sections": [s.to_dict() for s in sections]},
            metrics={"sections": len(sections), "pages_stamped": stamped},
        )
