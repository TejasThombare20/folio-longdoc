"""Query Router (3.16) — classify a query and select the answering path.

Different query types need fundamentally different representations; one fixed
strategy fails some of them. The router classifies each query and routes it:

    DIGEST        global / full / section summarization      -> Digest Tree
    MAP_SECTIONS  precise / comparison / extraction          -> Document Map + raw sections
    CONTRADICTION inconsistency / contradiction detection    -> Contradiction Engine

For MAP_SECTIONS it also names the sections to load (using the document map), so the
raw-text path stays within 128K by construction — only a handful of sections are
fetched, never the whole document.

Domain-general prompt, tool-call output.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from app.llm.base import LLMClient
from app.llm.factory import get_llm
from app.query.document_map import DocumentMap


class Route(str, Enum):
    DIGEST = "DIGEST"
    MAP_SECTIONS = "MAP_SECTIONS"
    CONTRADICTION = "CONTRADICTION"


SYSTEM_PROMPT = """You route a user's question about a document to the correct answering path. You make no assumptions about the document's domain.

Choose exactly one route:
- DIGEST: the question asks for a summary or overview (the whole document or a topic/section in general terms).
- MAP_SECTIONS: the question needs specific facts, figures, comparisons across parts, or extraction of entities/risks/decisions. These are answered from specific raw sections.
- CONTRADICTION: the question asks about inconsistencies, contradictions, mismatches, or whether statements conflict.

You are given a DOCUMENT MAP (section ids, headings, entities, predicates, summaries). For MAP_SECTIONS, list the section_ids most relevant to the question (pick only the few that matter). For DIGEST or CONTRADICTION, sections_hint may be empty.

Respond by calling the route tool."""

ROUTE_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "route",
        "description": "Classify the query and (for MAP_SECTIONS) name the relevant sections.",
        "parameters": {
            "type": "object",
            "properties": {
                "route": {"type": "string", "enum": ["DIGEST", "MAP_SECTIONS", "CONTRADICTION"]},
                "sections_hint": {"type": "array", "items": {"type": "string"}},
                "reasoning": {"type": "string"},
            },
            "required": ["route", "reasoning"],
        },
    },
}


@dataclass
class RouteDecision:
    route: Route
    sections_hint: list[str] = field(default_factory=list)
    reasoning: str = ""


class QueryRouter:
    def __init__(self, llm: Optional[LLMClient] = None, model: Optional[str] = None):
        self.llm = llm or get_llm()
        self.model = model

    def route(self, query: str, document_map: Optional[DocumentMap] = None) -> RouteDecision:
        map_text = document_map.render() if document_map else "(no document map provided)"
        prompt = (f"DOCUMENT MAP:\n{map_text}\n\nUSER QUESTION: {query}\n\n"
                  f"Route this question. Call the route tool.")
        call = self.llm.call_tool(
            prompt, tools=[ROUTE_TOOL], tool_choice="route",
            system=SYSTEM_PROMPT, model=self.model, max_tokens=400,
        )
        a = call.arguments
        raw = str(a.get("route", "DIGEST")).strip().upper()
        try:
            route = Route(raw)
        except ValueError:
            route = Route.DIGEST
        hints = a.get("sections_hint") or []
        hints = [str(h).strip() for h in hints if str(h).strip()]
        return RouteDecision(route=route, sections_hint=hints,
                             reasoning=str(a.get("reasoning", "")))
