"""Contradiction step — Command wrapper over the contradiction engine.

Code generates a tiny candidate pool (bucket / arithmetic / ordering); the Judge LLM
only ADJUDICATES each into the 5-way taxonomy; the Report Agent splits confirmed vs.
benign-with-explanation. The LLM never open-scans for contradictions.
"""

from __future__ import annotations

from app.contradiction.candidate_pool import CandidatePool
from app.contradiction.judge_agent import JudgeAgent
from app.contradiction.report_agent import ReportAgent
from app.models.claims import ClaimCard, OrderingRelation
from app.pipeline.base import PipelineStep, StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName


class ContradictionStep(PipelineStep):
    name = StepName.CONTRADICTION

    def execute(self, ctx: PipelineContext) -> StepResult:
        eg = ctx.require_step_output(StepName.ENTITY_GRAPH.value)
        cards = [ClaimCard(**c) for c in eg["cards"]]
        relations = [OrderingRelation(**r) for r in eg.get("relations", [])]

        candidates = CandidatePool().build(cards, relations)
        judged = []
        if candidates:
            judge = JudgeAgent(llm=ctx.agent_llm("judge"), model=ctx.settings.groq_model_reasoning)
            judged = judge.judge_all(candidates)
        report = ReportAgent().build(judged).to_dict()

        return StepResult(
            output={"report": report},
            metrics={"candidates": len(candidates), **report["summary"]},
        )
