"""Document-map step — Command wrapper over the Document Map Builder (pure code).

Builds the symbolic per-section index (heading, pages, entities, canonical predicates,
summary) the router scans at query time to pick which raw sections to load. Uses the
ENRICHED cards (entity_id / predicate_canonical from the entity-graph step) so the map
indexes canonical entities/predicates, not raw surface forms.
"""

from __future__ import annotations

from collections import defaultdict

from app.ingestion.segmenter import Section
from app.models.claims import ClaimCard, SectionExtract
from app.pipeline.base import PipelineStep, StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName
from app.query.document_map import DocumentMapBuilder


class DocumentMapStep(PipelineStep):
    name = StepName.DOCUMENT_MAP

    def execute(self, ctx: PipelineContext) -> StepResult:
        seg = ctx.require_step_output(StepName.SEGMENT.value)
        ext = ctx.require_step_output(StepName.EXTRACT.value)
        eg = ctx.require_step_output(StepName.ENTITY_GRAPH.value)

        sections = [Section(**d) for d in seg["sections"]]
        summaries = {s["section_id"]: s.get("summary", "") for s in ext["sections"]}

        by_section: dict[str, list[ClaimCard]] = defaultdict(list)
        for cd in eg["cards"]:
            by_section[cd.get("provenance")].append(ClaimCard(**cd))

        extracts = {
            sec.section_id: SectionExtract(
                section_id=sec.section_id,
                summary=summaries.get(sec.section_id, ""),
                claims=by_section.get(sec.section_id, []),
                relations=[],
            )
            for sec in sections
        }

        doc_map = DocumentMapBuilder().build(sections, extracts)
        return StepResult(output=doc_map.to_dict(), metrics={"entries": len(doc_map.entries)})
