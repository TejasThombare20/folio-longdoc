"""Markdown step — Command wrapper over the Marker-based Markdown Converter.

Marker recovers real headings + clean tables (MarkItDown emitted zero headings on this
PDF). It is CPU-slow, so it's a deliberate one-time cost; the result is cached on disk
and stored in Postgres. The markdown is the canonical text the Segmenter splits.
"""

from __future__ import annotations

from app.ingestion.markdown_converter import MarkdownConverter
from app.pipeline.base import PipelineStep, StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName


class MarkdownStep(PipelineStep):
    name = StepName.MARKDOWN

    def execute(self, ctx: PipelineContext) -> StepResult:
        converter = MarkdownConverter()
        with ctx.materialize_pdf() as path:
            result = converter.convert(str(path))
        return StepResult(
            output={
                "markdown": result.markdown,
                "from_cache": result.from_cache,
                "first_page": result.first_page,
                "last_page": result.last_page,
            },
            metrics={"chars": len(result.markdown), "from_cache": result.from_cache},
        )
