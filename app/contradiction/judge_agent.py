"""Judge Agent (3.14) — LLM adjudicates each candidate (it never searches).

For each mechanically-generated candidate, the Judge looks at the conflicting
claims (and their raw sentences) and classifies the situation into a five-way
taxonomy:

    CONTRADICTION   genuine conflict
    EXCEPTION       a carve-out / scope exception explains the difference
    TEMPORAL_UPDATE scheduled change over non-overlapping periods (e.g. FY2023 vs FY2024)
    SUPERSEDED      one statement explicitly replaces the other (an amendment)
    CONSISTENT      not actually in conflict

Why a taxonomy (not a yes/no): a binary check floods the report with false alarms on
rate revisions and scope exceptions. The taxonomy converts would-be false positives
into correct, explained negatives. Research basis: LLMs verify PRESENTED candidates
far more reliably than they FIND contradictions by open scanning (ContraDoc).

Pre-confirmed candidates (arithmetic, cycle) are still shown to the Judge, but only
so it can note an innocent explanation (a rounding/tax line); the conflict itself is
already proven by code.

Domain-general prompt, tool-call output.
"""

from __future__ import annotations

from typing import Optional

from app.config import get_settings
from app.llm.base import LLMClient, coerce_optional_str
from app.llm.factory import get_llm
from app.models.contradictions import (
    Candidate, CandidateStatus, JudgedCandidate, Verdict,
)

SYSTEM_PROMPT = """You are an adjudicator. You are given ONE candidate conflict that was found mechanically in a document, together with the specific claims involved and their source sentences. Your job is NOT to search for problems — it is to classify THIS candidate into exactly one verdict:

- CONTRADICTION: the claims genuinely conflict and cannot both be true as stated.
- EXCEPTION: the difference is explained by a stated carve-out / scope exception (e.g. one applies only in a special case).
- TEMPORAL_UPDATE: the values differ but apply to non-overlapping time periods (e.g. one period vs a later period) — a scheduled change, not a conflict.
- SUPERSEDED: one statement explicitly replaces the other (an amendment / revision / restatement).
- CONSISTENT: the claims do not actually conflict (e.g. different things, rounding, or compatible).

Rules:
- The claims in a bucket candidate have ALREADY been determined to be about the SAME entity and the SAME property by an upstream resolver. Do NOT re-question that — even if the surface names differ (e.g. "the Bank" vs "the Company" may be the same resolved entity). Judge only whether the VALUES conflict.
- Use the qualifiers and sentences to decide. Non-overlapping periods => TEMPORAL_UPDATE. An explicit "amended/revised/restated/with effect from" => SUPERSEDED. A stated carve-out => EXCEPTION.
- If the candidate was already proven by code (an arithmetic mismatch or an ordering cycle), it is a real conflict UNLESS the surrounding text gives an innocent explanation (e.g. rounding, a tax/other line not counted) — then label accordingly.
- Give a severity ("high"/"medium"/"low") for CONTRADICTION, else null.
- Respond by calling the judge tool."""

JUDGE_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "judge",
        "description": "Classify the candidate conflict into the five-way taxonomy.",
        "parameters": {
            "type": "object",
            "properties": {
                "verdict": {
                    "type": "string",
                    "enum": ["CONTRADICTION", "EXCEPTION", "TEMPORAL_UPDATE",
                             "SUPERSEDED", "CONSISTENT"],
                },
                "severity": {"type": ["string", "null"]},
                "reasoning": {"type": "string"},
            },
            "required": ["verdict", "reasoning"],
        },
    },
}


def _render_candidate(candidate: Candidate) -> str:
    lines = [f"CANDIDATE {candidate.id} ({candidate.kind.value}, {candidate.status.value})",
             f"Mechanical finding: {candidate.summary}", ""]
    if candidate.detail:
        lines.append(f"Detail: {candidate.detail}")
    if candidate.cards:
        # For bucket mismatches, make the resolved identity explicit so the Judge
        # does not re-question entity/property identity already settled upstream.
        eid = candidate.detail.get("entity_id")
        pred = candidate.detail.get("predicate")
        if eid and pred:
            lines.append(
                f"\nNOTE: all claims below were resolved to the SAME entity "
                f"({eid}) and the SAME property ({pred}). The differing surface "
                f"names are aliases of one entity. Judge only the value conflict."
            )
        lines.append("\nConflicting claims:")
        for i, c in enumerate(candidate.cards, 1):
            val = f"{c.value}{(' ' + c.unit) if c.unit else ''}"
            lines.append(f"  Claim {i}: subject={c.subject_raw!r} predicate={c.predicate_raw!r} "
                         f"value={val} qualifiers={c.qualifiers} (from {c.provenance})")
            lines.append(f"            sentence: {c.raw_sentence!r}")
    if candidate.relations:
        lines.append("\nOrdering relations forming the cycle:")
        for r in candidate.relations:
            lines.append(f"  {r.from_event} --{r.relation}--> {r.to_event} (from {r.provenance})")
    return "\n".join(lines)


class JudgeAgent:
    def __init__(self, llm: Optional[LLMClient] = None, model: Optional[str] = None):
        # Adjudication is reasoning-heavy; default to the strong reasoning model.
        self.llm = llm or get_llm()
        self.model = model or get_settings().groq_model_reasoning

    def judge(self, candidate: Candidate) -> JudgedCandidate:
        prompt = (_render_candidate(candidate) +
                  "\n\nClassify this candidate. Call the judge tool.")
        call = self.llm.call_tool(
            prompt, tools=[JUDGE_TOOL], tool_choice="judge",
            system=SYSTEM_PROMPT, model=self.model, max_tokens=512,
        )
        a = call.arguments
        raw_verdict = str(a.get("verdict", "CONSISTENT")).strip().upper()
        try:
            verdict = Verdict(raw_verdict)
        except ValueError:
            verdict = Verdict.CONSISTENT

        severity = coerce_optional_str(a.get("severity"))
        if verdict != Verdict.CONTRADICTION:
            severity = None  # severity only meaningful for a real contradiction

        return JudgedCandidate(
            candidate=candidate,
            verdict=verdict,
            severity=severity,
            reasoning=str(a.get("reasoning", "")),
        )

    def judge_all(self, candidates: list[Candidate]) -> list[JudgedCandidate]:
        return [self.judge(c) for c in candidates]
