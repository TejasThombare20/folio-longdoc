"""Report Agent (3.15) — assemble verdicts into the final deliverable.

A system that reports only positives is indistinguishable from a noise generator.
So the report separates CONFIRMED contradictions (with severity + citations) from
BENIGN cases (temporal updates, supersessions, exceptions, consistent) WITH their
explanations — the explained negatives are what demonstrate grounded reasoning.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.models.contradictions import JudgedCandidate, Verdict


@dataclass
class ContradictionReport:
    confirmed: list[JudgedCandidate] = field(default_factory=list)   # CONTRADICTION
    benign: list[JudgedCandidate] = field(default_factory=list)      # everything else

    def to_dict(self) -> dict:
        return {
            "summary": {
                "confirmed": len(self.confirmed),
                "benign": len(self.benign),
                "by_verdict": self._counts(),
            },
            "confirmed": [j.to_dict() for j in self.confirmed],
            "benign": [j.to_dict() for j in self.benign],
        }

    def _counts(self) -> dict:
        counts: dict[str, int] = {}
        for j in self.confirmed + self.benign:
            counts[j.verdict.value] = counts.get(j.verdict.value, 0) + 1
        return counts


class ReportAgent:
    def build(self, judged: list[JudgedCandidate]) -> ContradictionReport:
        report = ContradictionReport()
        for j in judged:
            if j.verdict == Verdict.CONTRADICTION:
                report.confirmed.append(j)
            else:
                report.benign.append(j)
        # most severe contradictions first
        order = {"high": 0, "medium": 1, "low": 2, None: 3}
        report.confirmed.sort(key=lambda j: order.get(j.severity, 3))
        return report

    def render_text(self, report: ContradictionReport) -> str:
        lines = ["=" * 64, "CONTRADICTION REPORT", "=" * 64]
        c = report.to_dict()["summary"]
        lines.append(f"Confirmed contradictions: {c['confirmed']}   "
                     f"Benign (explained): {c['benign']}")
        lines.append(f"By verdict: {c['by_verdict']}")

        lines.append("\n--- CONFIRMED CONTRADICTIONS ---")
        if not report.confirmed:
            lines.append("  (none)")
        for j in report.confirmed:
            cites = ", ".join(sorted({c.provenance for c in j.candidate.cards})) or "-"
            lines.append(f"\n  [{j.candidate.id}] severity={j.severity}  ({j.candidate.kind.value})")
            lines.append(f"     {j.candidate.summary}")
            lines.append(f"     reasoning: {j.reasoning}")
            lines.append(f"     citations: {cites}")

        lines.append("\n--- BENIGN (EXPLAINED) ---")
        if not report.benign:
            lines.append("  (none)")
        for j in report.benign:
            lines.append(f"\n  [{j.candidate.id}] {j.verdict.value}  ({j.candidate.kind.value})")
            lines.append(f"     {j.candidate.summary}")
            lines.append(f"     reasoning: {j.reasoning}")
        return "\n".join(lines)
