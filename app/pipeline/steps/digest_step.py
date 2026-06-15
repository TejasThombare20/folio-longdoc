"""Digest step — Command wrapper over the Digest Tree Builder.

Merges per-section summaries bottom-up into a single root digest (one LLM call per
parent node). Summarization queries are then answered from the root without re-reading
raw sections — the key to staying under the context ceiling for global queries.
"""

from __future__ import annotations

from app.pipeline.base import PipelineStep, StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName
from app.query.digest_tree import DigestNode, DigestTreeBuilder


class DigestStep(PipelineStep):
    name = StepName.DIGEST

    def execute(self, ctx: PipelineContext) -> StepResult:
        ext = ctx.require_step_output(StepName.EXTRACT.value)
        leaves = [
            DigestNode(
                id=sec["section_id"],
                level=0,
                summary=(sec.get("summary") or "").strip(),
                heading=sec.get("heading", ""),
                section_ids=[sec["section_id"]],
            )
            for sec in ext["sections"]
            if (sec.get("summary") or "").strip()
        ]
        if not leaves:
            return StepResult(output={"nodes": {}, "root_id": None}, metrics={"nodes": 0})

        builder = DigestTreeBuilder(llm=ctx.agent_llm("digest"), model=ctx.settings.groq_model)
        tree = builder.build(leaves)
        return StepResult(
            output=tree.to_dict(),
            metrics={"nodes": len(tree.nodes), "root_id": tree.root_id},
        )
