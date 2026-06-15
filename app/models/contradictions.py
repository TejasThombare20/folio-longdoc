"""Data models for the Contradiction Engine.

A Candidate is a SUSPECTED conflict produced mechanically by code (bucket collision,
arithmetic mismatch, ordering cycle). The LLM Judge later turns each Candidate into a
JudgedCandidate with a five-way verdict. The LLM never searches for contradictions —
it only adjudicates these pre-generated candidates.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Optional

from app.models.claims import ClaimCard, OrderingRelation


class CandidateKind(str, Enum):
    BUCKET_MISMATCH = "bucket_mismatch"     # same (entity,predicate), different values
    ARITHMETIC = "arithmetic"               # total != sum of parts
    ORDERING_CYCLE = "ordering_cycle"       # transitive ordering impossibility


class CandidateStatus(str, Enum):
    CANDIDATE = "candidate"          # a suspected conflict; the Judge decides if real
    PRE_CONFIRMED = "pre_confirmed"  # code already PROVED the conflict (arithmetic/cycle)


class Verdict(str, Enum):
    CONTRADICTION = "CONTRADICTION"      # genuine conflict
    EXCEPTION = "EXCEPTION"              # a carve-out / scope exception explains it
    TEMPORAL_UPDATE = "TEMPORAL_UPDATE"  # scheduled change over non-overlapping periods
    SUPERSEDED = "SUPERSEDED"            # one statement replaces the other (amendment)
    CONSISTENT = "CONSISTENT"            # not actually in conflict


@dataclass
class Candidate:
    id: str
    kind: CandidateKind
    status: CandidateStatus
    summary: str                                  # human-readable description
    cards: list[ClaimCard] = field(default_factory=list)
    relations: list[OrderingRelation] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)   # kind-specific extras

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind.value,
            "status": self.status.value,
            "summary": self.summary,
            "cards": [c.to_dict() for c in self.cards],
            "relations": [r.to_dict() for r in self.relations],
            "detail": self.detail,
        }


@dataclass
class JudgedCandidate:
    candidate: Candidate
    verdict: Verdict
    severity: Optional[str]       # e.g. "high" | "medium" | "low" | None
    reasoning: str

    def to_dict(self) -> dict:
        return {
            "candidate_id": self.candidate.id,
            "kind": self.candidate.kind.value,
            "verdict": self.verdict.value,
            "severity": self.severity,
            "reasoning": self.reasoning,
            "summary": self.candidate.summary,
        }
