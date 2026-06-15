"""Extract step — Command wrapper over the Local Agent (per-section extraction).

Runs the Local Agent on each section to emit claim cards + ordering relations + a
summary. RESUMABLE (§15.4): progress is checkpointed after each section, so a retry
skips sections already done instead of re-spending the token budget.
"""

from __future__ import annotations

from app.ingestion.local_agent import LocalAgent
from app.ingestion.segmenter import Section
from app.pipeline.base import PipelineStep, StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName


class ExtractStep(PipelineStep):
    name = StepName.EXTRACT

    def execute(self, ctx: PipelineContext) -> StepResult:
        seg = ctx.require_step_output(StepName.SEGMENT.value)
        sections = [Section(**d) for d in seg["sections"]]
        agent = LocalAgent(llm=ctx.agent_llm("local_agent"), model=ctx.settings.groq_model_reasoning)

        # Resume from any committed partial output.
        prior = ctx.get_step_output(self.name.value) or {}
        done: dict[str, dict] = {s["section_id"]: s for s in prior.get("sections", [])}

        for sec in sections:
            if sec.section_id in done:
                continue
            ex = agent.extract(sec)
            done[sec.section_id] = {
                "section_id": sec.section_id,
                "heading": sec.heading,
                "summary": ex.summary,
                "claims": [c.to_dict() for c in ex.claims],
                "relations": [r.to_dict() for r in ex.relations],
            }
            ctx.checkpoint(
                output={"sections": list(done.values())},
                metrics={"done": list(done.keys()), "total": len(sections)},
            )

        order = {s.section_id: i for i, s in enumerate(sections)}
        results = sorted(done.values(), key=lambda r: order.get(r["section_id"], 1 << 30))
        return StepResult(
            output={"sections": results},
            metrics={
                "done": [r["section_id"] for r in results],
                "total": len(sections),
                "cards": sum(len(r["claims"]) for r in results),
                "relations": sum(len(r["relations"]) for r in results),
            },
        )
