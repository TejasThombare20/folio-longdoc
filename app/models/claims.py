"""Core data models for extracted knowledge — domain-general.

These mirror the architecture PDF (3.4) but carry NO domain assumptions: a claim
is a (subject, predicate, value) triple with qualifiers and provenance, whether the
document is a contract, a filing, a manual, or a financial report.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Any, Optional


@dataclass
class ClaimCard:
    """One atomic, decontextualized fact.

    subject/predicate are kept RAW here; the entity graph + vocabulary agent later
    canonicalize them (subject -> entity_id, predicate_raw -> predicate_canonical).
    The qualifiers field is critical: it is what later distinguishes a genuine
    contradiction from a scheduled revision / scope exception.
    """

    subject_raw: str
    predicate_raw: str
    value: Optional[Any]              # number when numeric, else string/None
    unit: Optional[str]
    qualifiers: dict[str, Any]
    raw_sentence: str
    provenance: str                  # section_id (+ page when available)
    # populated downstream:
    id: Optional[str] = None
    entity_id: Optional[str] = None
    predicate_canonical: Optional[str] = None
    tags: list[str] = field(default_factory=list)   # e.g. ["TOTAL"] / ["PART"]
    part_of: Optional[str] = None                    # links a PART to its TOTAL

    def to_dict(self) -> dict:
        return asdict(self)

    def context_block(self) -> str:
        """Render the full card for an LLM prompt — gives agents max context."""
        val = self.value if self.value is not None else "(none)"
        unit = f" {self.unit}" if self.unit else ""
        qual = json.dumps(self.qualifiers) if self.qualifiers else "{}"
        return (
            f"  subject:    {self.subject_raw}\n"
            f"  predicate:  {self.predicate_raw}\n"
            f"  value:      {val}{unit}\n"
            f"  qualifiers: {qual}\n"
            f"  sentence:   {self.raw_sentence}\n"
            f"  provenance: {self.provenance}"
        )


@dataclass
class OrderingRelation:
    """A 'must happen before' relation between two events (for cycle detection)."""

    relation: str                    # e.g. "BEFORE"
    from_event: str
    to_event: str
    provenance: str
    id: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SectionExtract:
    """Everything one Local Agent produced for one section."""

    section_id: str
    summary: str
    claims: list[ClaimCard] = field(default_factory=list)
    relations: list[OrderingRelation] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "section_id": self.section_id,
            "summary": self.summary,
            "claims": [c.to_dict() for c in self.claims],
            "relations": [r.to_dict() for r in self.relations],
        }
