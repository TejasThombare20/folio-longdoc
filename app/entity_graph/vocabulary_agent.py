"""Vocabulary Agent (3.9) — per-card incremental predicate canonicalizer (LLM).

Collapses synonymous PREDICATE phrases into canonical enum names so that two claims
describing the same property land in the same (entity, predicate) bucket. Without
this, "amount" and "balance as at year end" would never be compared. This is where
semantic intelligence lives instead of embeddings (which the no-RAG constraint bans).

Design (per user direction)
---------------------------
- Kept SEPARATE from the Entity Resolver (two agents, two calls per card).
- Processes CARD-BY-CARD and receives the FULL card for context — the value, unit,
  qualifiers and sentence help decide what property the predicate really denotes
  (e.g. "minimum ... ratio" required vs an actual "... ratio" reported are different
  properties even though the phrases look similar).
- Incremental: maintains a growing PredicateRegistry; the first occurrence of a
  property defines its canonical enum + description, later phrases match against it
  (exact-string cache => one LLM call per UNIQUE predicate phrase).

Tradeoff vs the original global approach: we lose the "see all predicates at once"
view, but gain full per-claim context and far simpler wiring. Subsequent phrases
still match against the whole registry, so synonym grouping is preserved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from app.config import get_settings
from app.llm.base import LLMClient, coerce_bool, coerce_optional_str
from app.llm.factory import get_llm
from app.models.claims import ClaimCard


@dataclass
class Predicate:
    enum: str
    members: list[str]
    description: str

    def render(self) -> str:
        return f"  [{self.enum}] = {', '.join(self.members)} — {self.description}"


@dataclass
class PredicateRegistry:
    predicates: dict[str, Predicate] = field(default_factory=dict)   # enum -> Predicate
    raw_to_enum: dict[str, str] = field(default_factory=dict)        # raw phrase -> enum

    def lookup(self, raw: str) -> Optional[str]:
        return self.raw_to_enum.get(raw.strip().lower())

    def add(self, enum: str, raw: str, description: str) -> str:
        self.predicates[enum] = Predicate(enum=enum, members=[raw], description=description)
        self.raw_to_enum[raw.strip().lower()] = enum
        return enum

    def add_member(self, raw: str, enum: str) -> None:
        self.raw_to_enum[raw.strip().lower()] = enum
        p = self.predicates.get(enum)
        if p and raw not in p.members:
            p.members.append(raw)

    def render_known(self) -> str:
        if not self.predicates:
            return "  (none yet — this is the first predicate)"
        return "\n".join(p.render() for p in self.predicates.values())

    def to_dict(self) -> dict:
        return {"predicates": {k: vars(v) for k, v in self.predicates.items()},
                "raw_to_enum": self.raw_to_enum}

    @classmethod
    def from_dict(cls, d: dict) -> "PredicateRegistry":
        """Rebuild a registry from to_dict() output (for resumable entity_graph)."""
        reg = cls()
        for enum, pd in d.get("predicates", {}).items():
            reg.predicates[enum] = Predicate(
                enum=pd["enum"], members=list(pd.get("members", [])),
                description=pd.get("description", ""),
            )
        reg.raw_to_enum = dict(d.get("raw_to_enum", {}))
        return reg


SYSTEM_PROMPT = """You normalize the PREDICATE of a claim into a canonical property name. You make no assumptions about the document's domain.

You are given ONE claim (with its full context) and the registry of canonical predicates seen so far (each: an UPPER_SNAKE_CASE enum, the phrases mapped to it, and a description).

Decide ONE of:
- The claim's predicate denotes a property ALREADY in the registry -> return that enum.
- It is a NEW property -> create a concise UPPER_SNAKE_CASE enum and a one-line description.

Rules:
- Group phrases that mean the SAME underlying property even if worded differently.
- Use the claim's value, unit and qualifiers as context: e.g. a MINIMUM/required threshold is a different property from an actual reported figure, even if the words overlap.
- Keep genuinely different properties separate. When unsure, create a new property.
- Respond by calling the canonicalize_predicate tool."""

CANON_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "canonicalize_predicate",
        "description": "Map the claim's predicate to an existing canonical enum, or create a new one.",
        "parameters": {
            "type": "object",
            "properties": {
                "is_new_property": {"type": ["boolean", "string"]},
                "matches_enum": {
                    "type": ["string", "null"],
                    "description": "Existing canonical enum when not new, else null.",
                },
                "enum": {
                    "type": ["string", "null"],
                    "description": "UPPER_SNAKE_CASE canonical name (required when new).",
                },
                "description": {"type": ["string", "null"]},
                "confidence": {"type": "string"},
                "reasoning": {"type": "string"},
            },
            "required": ["is_new_property", "confidence", "reasoning"],
        },
    },
}

PROMPT_TEMPLATE = """KNOWN PREDICATES (registry so far):
{known}

FULL CLAIM (canonicalize this claim's PREDICATE):
{card}

Is this predicate an existing property or new? Call canonicalize_predicate."""


def _slug_enum(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").upper()
    return s[:40] or "PROPERTY"


@dataclass
class PredicateResolution:
    raw: str
    enum: str
    is_new: bool
    confidence: str
    reasoning: str


class VocabularyAgent:
    def __init__(self, llm: Optional[LLMClient] = None, model: Optional[str] = None):
        # Predicate grouping is reasoning-heavy; default to the reasoning model.
        self.llm = llm or get_llm()
        self.model = model or get_settings().groq_model_reasoning

    def canonicalize_card(self, card: ClaimCard, registry: PredicateRegistry) -> PredicateResolution:
        raw = (card.predicate_raw or "").strip()
        if not raw:
            raise ValueError("empty predicate")

        # Exact-phrase cache: one LLM call per UNIQUE predicate phrase.
        hit = registry.lookup(raw)
        if hit:
            return PredicateResolution(raw=raw, enum=hit, is_new=False,
                                       confidence="high", reasoning="exact phrase already canonicalized")

        prompt = PROMPT_TEMPLATE.format(known=registry.render_known(), card=card.context_block())
        call = self.llm.call_tool(
            prompt, tools=[CANON_TOOL], tool_choice="canonicalize_predicate",
            system=SYSTEM_PROMPT, model=self.model, max_tokens=512,
        )
        a = call.arguments
        is_new = coerce_bool(a.get("is_new_property"), default=True)
        matches = coerce_optional_str(a.get("matches_enum"))
        confidence = str(a.get("confidence", "medium")).lower()

        if (not is_new) and matches in registry.predicates:
            registry.add_member(raw, matches)
            return PredicateResolution(raw=raw, enum=matches, is_new=False,
                                       confidence=confidence, reasoning=str(a.get("reasoning", "")))

        enum = _slug_enum(coerce_optional_str(a.get("enum")) or raw)
        description = coerce_optional_str(a.get("description")) or f"Property: {raw}."
        registry.add(enum, raw, description)
        return PredicateResolution(raw=raw, enum=enum, is_new=True,
                                   confidence=confidence, reasoning=str(a.get("reasoning", "")))
