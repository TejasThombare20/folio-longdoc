"""Total/Part tagger (integration gap #2) — auto-tag TOTAL/PART + part_of on cards.

The Arithmetic Validator only fires on cards carrying ``tags=["TOTAL"|"PART"]`` and a
shared ``part_of`` group key. Extraction emits neither, so without a tagging pass the
validator never runs on real data.

This is a DELIBERATELY CONSERVATIVE, code-only heuristic (no LLM, no embeddings): it
tags a group only when, within one section and one canonical predicate, there is
exactly one numeric "total-ish" card (its predicate/subject contains the word "total")
and at least two numeric non-total cards for that same canonical predicate. Anything
ambiguous is left untagged — a missed group is harmless (no candidate), a wrong group
would manufacture a false contradiction, so we err toward under-tagging.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from app.models.claims import ClaimCard


def _is_number(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, str):
        try:
            float(value.replace(",", "").replace("_", "").strip())
            return True
        except ValueError:
            return False
    return False


def _looks_total(card: ClaimCard) -> bool:
    text = f"{card.predicate_raw} {card.subject_raw}".lower()
    return "total" in text or "aggregate" in text


def tag_totals_and_parts(cards: list[ClaimCard]) -> int:
    """Tag TOTAL/PART + part_of in place. Returns the number of groups tagged."""
    # Group numeric cards by (section, canonical predicate). Requires canonicalization
    # to have run first (predicate_canonical set by the Vocabulary Agent).
    groups: dict[tuple[str, str], list[ClaimCard]] = defaultdict(list)
    for c in cards:
        if c.predicate_canonical and _is_number(c.value):
            groups[(c.provenance, c.predicate_canonical)].append(c)

    tagged_groups = 0
    for (_section, _predicate), members in groups.items():
        totals = [c for c in members if _looks_total(c)]
        parts = [c for c in members if not _looks_total(c)]
        # Exactly one total + at least two parts → a clean, checkable group.
        if len(totals) != 1 or len(parts) < 2:
            continue
        key = f"{_section}:{_predicate}"
        totals[0].tags = list({*totals[0].tags, "TOTAL"})
        totals[0].part_of = key
        for p in parts:
            p.tags = list({*p.tags, "PART"})
            p.part_of = key
        tagged_groups += 1
    return tagged_groups
