"""OCR step — Command wrapper over the OCR Agent (hybrid text-layer + Tesseract)."""

from __future__ import annotations

from app.ingestion.ocr_agent import OCRAgent
from app.pipeline.base import PipelineStep, StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName


class OcrStep(PipelineStep):
    name = StepName.OCR

    def execute(self, ctx: PipelineContext) -> StepResult:
        agent = OCRAgent()
        with ctx.materialize_pdf() as path:
            pages = [p.to_dict() for p in agent.process(str(path))]
        ctx.set_page_count(len(pages))
        return StepResult(
            output={"pages": pages},
            metrics={
                "total": len(pages),
                "ocr_pages": sum(1 for p in pages if p["source"] == "ocr"),
                "empty_pages": sum(1 for p in pages if p["source"] == "empty"),
            },
        )
