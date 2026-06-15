"""Entity Resolver — incremental, description-driven entity registry (LLM).

Replaces the thin "lookup-then-resolve" split with a single incremental resolver
that builds a RICH registry. Each entity carries:

    id          opaque key (E1, E2, ...)
    enum        canonical UPPER_SNAKE name (e.g. ICICI_BANK) — human-readable id
    names       every surface form seen for it (the Bank, ICICI Bank Limited, ...)
    description one line describing what the entity is

Why descriptions
----------------
The earlier resolver wrongly merged "the Bank" -> Reserve Bank of India because it
only saw bare names. Descriptions give the LLM the context to disambiguate: if E1's
description says "the primary reporting entity / issuer of this document", then
"the Bank" / "the Company" / "the Group" route there correctly.

How it runs
-----------
Sequentially over the UNIQUE subject strings (exact-string cache => one LLM call per
distinct surface form, not per card):

  - registry empty  -> first subject becomes E1; the LLM generates its enum+description.
  - thereafter      -> the prompt includes the whole registry (id, enum, names,
                       description); the LLM either matches an existing id or creates a
                       new entity (generating enum+description for it).

Domain-general prompt, tool-call output, fail-loud. Conservative: only commits a
merge on high confidence, else treats the subject as a new distinct entity.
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
class Entity:
    id: str
    enum: str
    names: list[str]
    description: str

    def render(self) -> str:
        aliases = ", ".join(self.names)
        return f"  {self.id} [{self.enum}] = {aliases} — {self.description}"


@dataclass
class EntityRegistry:
    entities: dict[str, Entity] = field(default_factory=dict)
    surface_to_id: dict[str, str] = field(default_factory=dict)
    _next: int = 1

    def _new_id(self) -> str:
        eid = f"E{self._next}"
        self._next += 1
        return eid

    def lookup(self, name: str) -> Optional[str]:
        return self.surface_to_id.get(name.strip().lower())

    def add_entity(self, enum: str, name: str, description: str) -> Entity:
        eid = self._new_id()
        ent = Entity(id=eid, enum=enum, names=[name], description=description)
        self.entities[eid] = ent
        self.surface_to_id[name.strip().lower()] = eid
        return ent

    def seed_primary(self, name: str, enum: Optional[str] = None,
                     description: Optional[str] = None) -> Entity:
        """Seed the document's PRIMARY entity so bare references resolve correctly.

        Auto-generated descriptions ("An Indian bank") don't carry the 'primary'
        signal, so 'the Bank'/'the Company'/'the Group' fail to route there. Seeding
        an explicit primary entity fixes that deterministically.
        """
        desc = description or (
            "PRIMARY REPORTING ENTITY — the organization this document is about. "
            "Bare references such as 'the Bank', 'the Company', 'the Group', or "
            "'the Issuer' refer to THIS entity."
        )
        return self.add_entity(enum or name, name, desc)

    def add_surface(self, name: str, entity_id: str) -> None:
        ent = self.entities.get(entity_id)
        if not ent:
            return
        self.surface_to_id[name.strip().lower()] = entity_id
        if name not in ent.names:
            ent.names.append(name)

    def render_known(self) -> str:
        if not self.entities:
            return "  (none yet — this is the first entity)"
        return "\n".join(e.render() for e in self.entities.values())

    def to_dict(self) -> dict:
        return {
            "entities": {eid: vars(e) for eid, e in self.entities.items()},
            "surface_to_id": self.surface_to_id,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "EntityRegistry":
        """Rebuild a registry from to_dict() output (for resumable entity_graph)."""
        reg = cls()
        for eid, ed in d.get("entities", {}).items():
            reg.entities[eid] = Entity(
                id=ed["id"], enum=ed["enum"], names=list(ed.get("names", [])),
                description=ed.get("description", ""),
            )
        reg.surface_to_id = dict(d.get("surface_to_id", {}))
        nums = [int(eid[1:]) for eid in reg.entities if eid[1:].isdigit()]
        reg._next = (max(nums) + 1) if nums else 1
        return reg


SYSTEM_PROMPT = """You maintain a registry of real-world entities mentioned in a document. You make no assumptions about the document's domain.

You are given ONE subject mention (the name and the sentence it appeared in) and the CURRENT registry of known entities. Each known entity shows: its id, a canonical enum, the aliases seen for it, and a short description.

Decide ONE of:
- The mention refers to an EXISTING entity -> return its id.
- The mention is a NEW entity -> create a concise UPPER_SNAKE_CASE enum and a one-line description for it.

Rules:
- DEFAULT TO NEW. Only match an existing entity when the mention is UNMISTAKABLY the same real-world thing (a full name and its short form/acronym, or a clear co-reference).
- NEVER match on a shared word or substring alone. A line-item that merely mentions a known entity (e.g. "Cash with <Org>") is its OWN entity, not that org.
- A bare reference like "the Bank" / "the Company" / "the Group" / "the Issuer" usually denotes the document's PRIMARY entity (the one the report is about) — match it there if such an entity exists; otherwise create it as the primary entity.
- The enum is a short generic identifier for the entity (e.g. a company's short name, or the line-item's name). The description is one neutral sentence.
- Use confidence "high" only for an unmistakable match. If in doubt, mark it new.
- Respond by calling the resolve_entity tool."""

RESOLVE_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "resolve_entity",
        "description": "Match the subject mention to an existing entity id, or create a new entity with an enum and description.",
        "parameters": {
            "type": "object",
            "properties": {
                # permissive types: open-source models stringify bools/nulls
                "is_new_entity": {"type": ["boolean", "string"]},
                "matches_entity_id": {
                    "type": ["string", "null"],
                    "description": "Existing entity id when not new (e.g. 'E2'), else null.",
                },
                "enum": {
                    "type": ["string", "null"],
                    "description": "UPPER_SNAKE_CASE canonical name for the entity (required when new).",
                },
                "description": {
                    "type": ["string", "null"],
                    "description": "One-line description of the entity (required when new).",
                },
                "confidence": {"type": "string"},
                "reasoning": {"type": "string"},
            },
            "required": ["is_new_entity", "confidence", "reasoning"],
        },
    },
}

PROMPT_TEMPLATE = """KNOWN ENTITIES (registry so far):
{known}

FULL CLAIM (the entity to place is this claim's SUBJECT):
{card}

Which entity is this claim's subject — an existing one, or new? Call resolve_entity."""


@dataclass
class Resolution:
    subject: str
    entity_id: str
    enum: str
    is_new_entity: bool
    confidence: str
    reasoning: str


def _slug_enum(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").upper()
    return s[:40] or "ENTITY"


class EntityResolver:
    def __init__(self, llm: Optional[LLMClient] = None, model: Optional[str] = None):
        # Entity disambiguation is reasoning-heavy; default to the reasoning model.
        self.llm = llm or get_llm()
        self.model = model or get_settings().groq_model_reasoning

    @staticmethod
    def _is_substring_merge(subject: str, entity: Entity) -> bool:
        """Reject merges where the subject merely CONTAINS the entity's name.

        'Cash and balances with Reserve Bank of India' must NOT merge into
        'Reserve Bank of India' — it is a distinct line-item that mentions the org.
        Triggers when an entity name appears as a proper substring of a longer
        subject phrase.
        """
        s = subject.strip().lower()
        for name in entity.names:
            n = name.strip().lower()
            if n and n != s and n in s and len(s.split()) > len(n.split()):
                return True
        return False

    def resolve(self, card: ClaimCard, registry: EntityRegistry) -> Resolution:
        subject = (card.subject_raw or "").strip()
        if not subject:
            raise ValueError("empty subject")

        # Exact-surface cache: one LLM call per UNIQUE subject string, not per card.
        hit = registry.lookup(subject)
        if hit:
            ent = registry.entities[hit]
            return Resolution(subject=subject, entity_id=hit, enum=ent.enum,
                              is_new_entity=False, confidence="high",
                              reasoning="exact surface already in registry")

        prompt = PROMPT_TEMPLATE.format(
            known=registry.render_known(), card=card.context_block(),
        )
        call = self.llm.call_tool(
            prompt, tools=[RESOLVE_TOOL], tool_choice="resolve_entity",
            system=SYSTEM_PROMPT, model=self.model, max_tokens=512,
        )
        a = call.arguments
        is_new = coerce_bool(a.get("is_new_entity"), default=True)
        matches = coerce_optional_str(a.get("matches_entity_id"))
        confidence = str(a.get("confidence", "medium")).lower()

        # Commit a merge only on: high confidence, valid target, AND it is not a
        # substring-merge (line-item that just mentions a known entity).
        if (not is_new) and matches in registry.entities and confidence == "high":
            if not self._is_substring_merge(subject, registry.entities[matches]):
                registry.add_surface(subject, matches)
                ent = registry.entities[matches]
                return Resolution(subject=subject, entity_id=matches, enum=ent.enum,
                                  is_new_entity=False, confidence=confidence,
                                  reasoning=str(a.get("reasoning", "")))
            # else: fall through and create a new entity instead of merging

        # Create a new entity (using the LLM's enum/description, or fallback).
        enum = coerce_optional_str(a.get("enum")) or _slug_enum(subject)
        description = coerce_optional_str(a.get("description")) or f"Mentioned as '{subject}'."
        ent = registry.add_entity(enum=_slug_enum(enum), name=subject, description=description)
        return Resolution(subject=subject, entity_id=ent.id, enum=ent.enum,
                          is_new_entity=True, confidence=confidence,
                          reasoning=str(a.get("reasoning", "")))
