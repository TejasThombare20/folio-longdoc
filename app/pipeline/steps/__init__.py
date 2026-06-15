"""Step registry — maps a step name to its Command implementation.

The runner looks steps up here; adding a step is a one-line registration. Steps are
cheap to construct (no heavy state), so we instantiate on demand.
"""

from __future__ import annotations

from app.pipeline.base import PipelineStep
from app.pipeline.steps.cleanup_step import CleanupStep
from app.pipeline.steps.contradiction_step import ContradictionStep
from app.pipeline.steps.digest_step import DigestStep
from app.pipeline.steps.document_map_step import DocumentMapStep
from app.pipeline.steps.entity_graph_step import EntityGraphStep
from app.pipeline.steps.extract_step import ExtractStep
from app.pipeline.steps.markdown_step import MarkdownStep
from app.pipeline.steps.ocr_step import OcrStep
from app.pipeline.steps.segment_step import SegmentStep

STEP_CLASSES: tuple[type[PipelineStep], ...] = (
    OcrStep,
    CleanupStep,
    MarkdownStep,
    SegmentStep,
    ExtractStep,
    EntityGraphStep,
    ContradictionStep,
    DigestStep,
    DocumentMapStep,
)

_REGISTRY: dict[str, type[PipelineStep]] = {cls.name.value: cls for cls in STEP_CLASSES}


def get_step(step_name: str) -> PipelineStep:
    cls = _REGISTRY.get(step_name)
    if cls is None:
        raise ValueError(f"Unknown pipeline step: {step_name!r}")
    return cls()
