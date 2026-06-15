"""Bucket Grouper (3.10) — pure code.

Group all canonical claim cards by (entity_id, predicate_canonical); flag groups
whose values disagree as candidates. This is O(n): one pass to bucket, then a tiny
comparison inside each bucket — never the O(n^2) all-pairs comparison.

Skips:
  - single-card buckets (nothing to compare)
  - buckets whose values are all identical after normalization

Subtype:
  - plain_mismatch   : values differ AND qualifiers are identical -> likely a real conflict
  - check_qualifiers : values differ but qualifiers also differ   -> maybe a temporal
                       update / scope exception; the Judge must look closer

The Bucket Grouper only PROPOSES candidates; it never decides if a conflict is real.
"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from app.models.claims import ClaimCard
from app.models.contradictions import Candidate, CandidateKind, CandidateStatus


def _norm_value(v: Any) -> Any:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 6)
    if v is None:
        return None
    return str(v).strip().lower()


def _qual_key(card: ClaimCard) -> str:
    return json.dumps(card.qualifiers or {}, sort_keys=True)


class BucketGrouper:
    def find_candidates(self, cards: list[ClaimCard]) -> list[Candidate]:
        buckets: dict[tuple[str, str], list[ClaimCard]] = defaultdict(list)
        for c in cards:
            if c.entity_id and c.predicate_canonical:
                buckets[(c.entity_id, c.predicate_canonical)].append(c)

        candidates: list[Candidate] = []
        idx = 0
        for (entity_id, predicate), group in buckets.items():
            if len(group) < 2:
                continue
            distinct_values = {_norm_value(c.value) for c in group}
            if len(distinct_values) < 2:
                continue  # identical values -> not a conflict, skip (no LLM)

            qual_keys = {_qual_key(c) for c in group}
            subtype = "plain_mismatch" if len(qual_keys) == 1 else "check_qualifiers"

            idx += 1
            values_repr = ", ".join(
                f"{c.value}{(' ' + c.unit) if c.unit else ''}" for c in group
            )
            candidates.append(Candidate(
                id=f"B{idx}",
                kind=CandidateKind.BUCKET_MISMATCH,
                status=CandidateStatus.CANDIDATE,
                summary=(f"({entity_id}, {predicate}) has conflicting values: "
                         f"{values_repr} [{subtype}]"),
                cards=list(group),
                detail={
                    "entity_id": entity_id,
                    "predicate": predicate,
                    "subtype": subtype,
                    "values": [c.value for c in group],
                },
            ))
        return candidates
