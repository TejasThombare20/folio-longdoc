"""Resolution Agent (3.8) — LLM, triggered on alias-table miss.

When a claim's subject is NOT in the alias table, this agent decides whether it
refers to an already-known entity or is a new one. It is skipped entirely when the
name is already known (cache hit), so the LLM is only consulted for the ambiguous
residue the Alias Scanner deliberately left behind.

Domain-general: the prompt names no industry or document type. Output is a TOOL
CALL (resolve_entity), not free-form JSON. Every decision is logged with reasoning,
and the alias table is updated so later sections benefit (the resolution is cached).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.entity_graph.alias_scanner import AliasTable
from app.llm.base import LLMClient, coerce_bool, coerce_optional_str
from app.llm.factory import get_llm

SYSTEM_PROMPT = """You resolve entity references in a document. Given an unknown name, the sentence it appeared in, and the list of entities already identified, decide whether the unknown name refers to ONE of the known entities or is a NEW entity.

Rules:
- DEFAULT TO NEW. Mark the name as a new entity unless it is UNMISTAKABLY the same real-world thing as a known entity (e.g. a full legal name and its declared short form/acronym).
- NEVER merge based on a shared word or substring. "Cash and balances with Reserve Bank of India" is NOT the entity "Reserve Bank of India"; "Capital" is NOT "Information Technology". A line-item that merely mentions a known entity is its own distinct entity.
- Generic items, metrics, totals, and line-items are their OWN entities unless literally the same item under another name.
- Only use confidence "high" when the match is an unmistakable alias. If you feel any doubt, mark it new with the reasoning.
- Always give brief reasoning. Respond by calling the resolve_entity tool."""

RESOLVE_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "resolve_entity",
        "description": "Resolve an unknown name to an existing entity id, or declare it new.",
        "parameters": {
            "type": "object",
            "properties": {
                # NOTE: types are intentionally permissive — open-source models
                # (Llama via Groq) often stringify booleans/nulls in tool args
                # ("true", "null"). We accept those and coerce in code, rather than
                # letting Groq's strict schema validation reject an otherwise-good call.
                "resolves_to": {
                    "type": ["string", "null"],
                    "description": "The existing entity id (e.g. 'E1') this name refers to, or null if new.",
                },
                "is_new_entity": {
                    "type": ["boolean", "string"],
                    "description": "true if this is a new entity, false otherwise.",
                },
                "confidence": {"type": "string"},
                "reasoning": {"type": "string"},
            },
            "required": ["resolves_to", "is_new_entity", "confidence", "reasoning"],
        },
    },
}

PROMPT_TEMPLATE = """KNOWN ENTITIES:
{known}

UNKNOWN NAME: {name}
SOURCE SENTENCE ({provenance}): {sentence}

Does the unknown name refer to one of the known entities, or is it new? Call resolve_entity."""


@dataclass
class Resolution:
    name: str
    resolves_to: Optional[str]
    is_new_entity: bool
    confidence: str
    reasoning: str


class ResolutionAgent:
    def __init__(self, llm: Optional[LLMClient] = None, model: Optional[str] = None):
        self.llm = llm or get_llm()
        self.model = model

    def resolve(
        self,
        name: str,
        sentence: str,
        provenance: str,
        table: AliasTable,
    ) -> Resolution:
        # Cache hit: never call the LLM for a name we already know.
        hit = table.lookup(name)
        if hit:
            return Resolution(name=name, resolves_to=hit, is_new_entity=False,
                              confidence="high", reasoning="already in alias table")

        known = "\n".join(
            f"  {eid} = {names[0]}" + (f" (aliases: {', '.join(names[1:])})" if len(names) > 1 else "")
            for eid, names in table.id_to_names.items()
        ) or "  (none yet)"

        prompt = PROMPT_TEMPLATE.format(
            known=known, name=name, provenance=provenance, sentence=sentence
        )
        call = self.llm.call_tool(
            prompt, tools=[RESOLVE_TOOL], tool_choice="resolve_entity",
            system=SYSTEM_PROMPT, model=self.model, max_tokens=512,
        )
        a = call.arguments
        resolves_to = coerce_optional_str(a.get("resolves_to"))
        is_new = coerce_bool(a.get("is_new_entity"), default=resolves_to is None)
        confidence = str(a.get("confidence", "medium")).lower()

        # Safety gate: only COMMIT a merge on HIGH confidence. A false merge
        # silently fuses two real entities and hides their contradictions, so
        # anything below high is downgraded to a new distinct entity.
        if not is_new and confidence != "high":
            is_new = True
            resolves_to = None

        # Update the table so later sections benefit (the resolution is cached).
        if is_new or not resolves_to:
            eid = table.add_group([name])
        else:
            eid = resolves_to
            table.surface_to_id.setdefault(name.strip().lower(), eid)
            table.id_to_names.setdefault(eid, [])
            if name not in table.id_to_names[eid]:
                table.id_to_names[eid].append(name)

        return Resolution(
            name=name,
            resolves_to=eid,
            is_new_entity=is_new,
            confidence=confidence,
            reasoning=str(a.get("reasoning", "")),
        )
