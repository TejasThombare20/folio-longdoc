"""Document Map Builder (3.6) — symbolic per-section index (code assembly).

The 'table of contents with notes' used at query time to decide WHICH raw sections
to load for precise / comparison / extraction queries. This is symbolic navigation,
NOT similarity search — constraint-safe (no embeddings, no vectors).

Each entry: section_id, heading, pages, the entities and canonical predicates present
in that section (from its claim cards), and the section summary. The whole map is
small (~10-20K tokens for a big document), so it fits in one context window and a
navigator/router can scan it to pick the few relevant sections.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from app.ingestion.segmenter import Section
from app.models.claims import SectionExtract


@dataclass
class MapEntry:
    section_id: str
    heading: str
    pages: str
    entities: list[str] = field(default_factory=list)     # entity ids/enums present
    predicates: list[str] = field(default_factory=list)   # canonical predicates present
    summary: str = ""

    def to_dict(self) -> dict:
        return {
            "section_id": self.section_id, "heading": self.heading, "pages": self.pages,
            "entities": self.entities, "predicates": self.predicates, "summary": self.summary,
        }


@dataclass
class DocumentMap:
    entries: list[MapEntry] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"entries": [e.to_dict() for e in self.entries]}

    @classmethod
    def from_dict(cls, d: dict) -> "DocumentMap":
        return cls(entries=[MapEntry(**e) for e in d.get("entries", [])])

    def render(self) -> str:
        """Compact text form for putting the map into a router/navigator prompt."""
        lines = []
        for e in self.entries:
            ents = ", ".join(e.entities) if e.entities else "-"
            preds = ", ".join(e.predicates) if e.predicates else "-"
            lines.append(
                f"{e.section_id} | {e.heading} | pages {e.pages or '?'}\n"
                f"    entities: {ents}\n    predicates: {preds}\n    summary: {e.summary}"
            )
        return "\n".join(lines)


class DocumentMapBuilder:
    def build(
        self,
        sections: list[Section],
        extracts: dict[str, SectionExtract],
    ) -> DocumentMap:
        """sections from the segmenter; extracts keyed by section_id from Local Agents."""
        entries: list[MapEntry] = []
        for sec in sections:
            ex = extracts.get(sec.section_id)
            entities: list[str] = []
            predicates: list[str] = []
            summary = ""
            if ex:
                summary = ex.summary
                # distinct entities/predicates present in this section's cards
                for c in ex.claims:
                    key_e = c.entity_id or c.subject_raw
                    if key_e and key_e not in entities:
                        entities.append(key_e)
                    key_p = c.predicate_canonical or c.predicate_raw
                    if key_p and key_p not in predicates:
                        predicates.append(key_p)
            entries.append(MapEntry(
                section_id=sec.section_id,
                heading=sec.heading,
                pages=getattr(sec, "pages", "") or "",
                entities=entities,
                predicates=predicates,
                summary=summary,
            ))
        return DocumentMap(entries=entries)
