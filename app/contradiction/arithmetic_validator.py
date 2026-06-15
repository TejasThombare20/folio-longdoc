"""Arithmetic Validator (3.11) — pure code.

Verify that a claim tagged as a TOTAL equals the sum of the claims tagged as its
PARTS. Pure arithmetic, zero hallucination risk — exactly the kind of check an LLM
gets wrong and code never does. A mismatch arrives at the Judge already CONFIRMED
(pre_confirmed); the Judge only checks the surrounding text for an innocent
explanation (a rounding note, a discount, a tax line) before final labeling.

Linkage convention
------------------
Cards are linked into a group by a shared `part_of` key:
    TOTAL card: tags contains "TOTAL", part_of = "<group key>"
    PART  cards: tags contains "PART",  part_of = "<group key>"
This tagging is set during extraction (or a tagging pass); the validator is agnostic
to where it came from.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from app.models.claims import ClaimCard
from app.models.contradictions import Candidate, CandidateKind, CandidateStatus


def _as_number(value) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.replace(",", "").replace("_", "").strip()
        try:
            return float(cleaned)
        except ValueError:
            return None
    return None


class ArithmeticValidator:
    def __init__(self, rel_tolerance: float = 0.005):
        # accept tiny rounding differences (0.5%) as consistent
        self.rel_tolerance = rel_tolerance

    def find_candidates(self, cards: list[ClaimCard]) -> list[Candidate]:
        groups: dict[str, list[ClaimCard]] = defaultdict(list)
        for c in cards:
            if c.part_of and ("TOTAL" in c.tags or "PART" in c.tags):
                groups[c.part_of].append(c)

        candidates: list[Candidate] = []
        idx = 0
        for group_key, members in groups.items():
            totals = [c for c in members if "TOTAL" in c.tags]
            parts = [c for c in members if "PART" in c.tags]
            if not totals or not parts:
                continue

            total = totals[0]
            total_val = _as_number(total.value)
            part_vals = [(_as_number(p.value), p) for p in parts]
            if total_val is None or any(v is None for v, _ in part_vals):
                continue  # non-numeric -> can't validate

            part_sum = sum(v for v, _ in part_vals)
            delta = total_val - part_sum
            denom = abs(total_val) or 1.0
            if abs(delta) / denom <= self.rel_tolerance:
                continue  # within tolerance -> consistent, skip

            idx += 1
            candidates.append(Candidate(
                id=f"A{idx}",
                kind=CandidateKind.ARITHMETIC,
                status=CandidateStatus.PRE_CONFIRMED,  # code already proved the mismatch
                summary=(f"Group '{group_key}': stated total {total_val:g} "
                         f"!= sum of parts {part_sum:g} (delta {delta:+g})"),
                cards=[total] + parts,
                detail={
                    "group": group_key,
                    "stated_total": total_val,
                    "sum_of_parts": part_sum,
                    "delta": delta,
                    "part_count": len(parts),
                },
            ))
        return candidates
