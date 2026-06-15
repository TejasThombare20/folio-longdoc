"""Candidate Pool (3.13) — merge the three mechanisms into one curated list.

This is the funnel that converts "find contradictions in 500 pages" (unreliable —
even strong LLMs fail at open scanning, per ContraDoc) into "verify these few
specific suspects" (a task LLMs do well). Bucket collisions and value mismatches
become CANDIDATEs; arithmetic and cycle conflicts arrive PRE_CONFIRMED.
"""

from __future__ import annotations

from app.models.claims import ClaimCard, OrderingRelation
from app.models.contradictions import Candidate
from app.contradiction.bucket_grouper import BucketGrouper
from app.contradiction.arithmetic_validator import ArithmeticValidator
from app.contradiction.ordering_graph import OrderingGraph


class CandidatePool:
    def __init__(self):
        self.bucket = BucketGrouper()
        self.arithmetic = ArithmeticValidator()
        self.ordering = OrderingGraph()

    def build(
        self,
        cards: list[ClaimCard],
        relations: list[OrderingRelation] | None = None,
    ) -> list[Candidate]:
        relations = relations or []
        candidates: list[Candidate] = []
        candidates += self.bucket.find_candidates(cards)
        candidates += self.arithmetic.find_candidates(cards)
        candidates += self.ordering.find_candidates(relations)

        # Renumber with a single K-series id so the Judge/report see a clean list.
        for i, cand in enumerate(candidates, start=1):
            cand.id = f"K{i}"
        return candidates
