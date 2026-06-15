"""Local Agent (3.4) — read ONE section, emit structured knowledge via a tool call.

Produces three artifacts per section:
  (a) atomic claim cards   — decontextualized (subject, predicate, value, qualifiers)
  (b) ordering relations   — 'X must happen before Y' (feeds cycle detection)
  (c) a short summary      — feeds the digest tree

Design choices (per user direction)
-----------------------------------
1. DOMAIN-GENERAL prompt. The instructions describe what an atomic claim is in the
   abstract — they name no company, no industry, no document type. The document
   supplies the domain; the prompt stays neutral so the same agent works on a
   contract, a filing, a manual, or a report.
2. TOOL-CALL output. The model does not return prose/JSON — it CALLS the `extract`
   tool with structured arguments (claims[], relations[], summary). We read the
   tool-call arguments directly. Fail-loud: if the model emits no valid tool call,
   the call_tool layer raises (no silent fallback).
"""

from __future__ import annotations

from typing import Optional

from app.config import get_settings
from app.ingestion.segmenter import Section
from app.llm.base import LLMClient
from app.llm.factory import get_llm
from app.models.claims import ClaimCard, OrderingRelation, SectionExtract

# --------------------------------------------------------------------------
# Domain-general system prompt — note: NO mention of ICICI, banks, finance, etc.
# --------------------------------------------------------------------------
SYSTEM_PROMPT = """You are a precise information-extraction agent. You read ONE section of a larger document and extract its factual content into structured records by calling the `extract` tool. You make no assumptions about the document's domain.

Extract three things:

1. CLAIMS — atomic, self-contained facts. Each claim is a (subject, predicate, value) triple:
   - subject: the entity the fact is about, written exactly as it appears (resolve pronouns to the named entity).
   - predicate: what is being asserted about the subject, as a short phrase.
   - value: the asserted value — a number when the fact is numeric (strip thousands separators and currency symbols; put the symbol/word in `unit`), otherwise a short string, or null if the predicate has no value.
   - unit: the unit of the value (e.g. a currency word, "%", "days", "years"), or null.
   - qualifiers: a JSON object of conditions that scope the fact — time periods, dates, versions, segments, "restated", "as amended", etc. These are critical: they distinguish a real contradiction from a scheduled revision. Capture every qualifier present; use {} only if there genuinely are none.
   - raw_sentence: the exact sentence (or smallest span) the claim came from.

   WHAT TO EXTRACT (be selective — quality over quantity):
   - Extract only SALIENT, checkable assertions: current-period figures, key totals, defined terms, limits/caps/thresholds, obligations, dates, rates, and named conditions — the facts a reviewer would cross-check or that could conflict with statements elsewhere.
   - For tables, especially historical/time-series tables (e.g. a metric shown across many past periods), DO NOT emit one claim per cell. Extract only the most recent / current value for each metric, plus anything explicitly highlighted. Skip old historical data points.
   - Do NOT invent facts not in the text. Do NOT extract vague narrative, boilerplate, or restate the same fact many times.
   - Aim for the meaningful claims in the section (typically a handful to a few dozen), not an exhaustive cell-by-cell dump.

2. RELATIONS — ordering/dependency relations of the form "X must happen before Y" (sequencing, prerequisites, deadlines relative to events). Only when the text states such an ordering. Each has from_event, to_event, and relation (usually "BEFORE").

3. SUMMARY — a 3-5 sentence neutral summary of the section.

Be faithful and literal. Never alter numbers. Call the `extract` tool exactly once with all results."""

PROMPT_TEMPLATE = """SECTION HEADING: {heading}
SECTION ID (use as provenance): {section_id}

SECTION TEXT:
---
{text}
---

Extract all claims, ordering relations, and a summary from this section by calling the `extract` tool."""


# --------------------------------------------------------------------------
# Tool schema — one `extract` tool taking lists (per user choice).
# --------------------------------------------------------------------------
EXTRACT_TOOL: dict = {
    "type": "function",
    "function": {
        "name": "extract",
        "description": "Emit all claims, ordering relations, and the summary extracted from the section.",
        "parameters": {
            "type": "object",
            "properties": {
                "claims": {
                    "type": "array",
                    "description": "Atomic factual claims found in the section.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "subject": {"type": "string"},
                            "predicate": {"type": "string"},
                            "value": {
                                "description": (
                                    "The asserted value: a number when numeric, a short "
                                    "string, a boolean, null, or a list of items when the "
                                    "fact is inherently a list."
                                ),
                                "type": ["number", "string", "boolean", "null", "array"],
                                "items": {"type": ["string", "number", "boolean"]},
                            },
                            "unit": {"type": ["string", "null"]},
                            "qualifiers": {
                                "type": "object",
                                "description": "Scoping conditions (time period, version, segment, 'restated', ...).",
                                "additionalProperties": True,
                            },
                            "raw_sentence": {"type": "string"},
                        },
                        "required": ["subject", "predicate", "value", "raw_sentence"],
                    },
                },
                "relations": {
                    "type": "array",
                    "description": "Ordering relations of the form 'from_event must happen before to_event'.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "relation": {"type": "string"},
                            "from_event": {"type": "string"},
                            "to_event": {"type": "string"},
                        },
                        "required": ["from_event", "to_event"],
                    },
                },
                "summary": {
                    "type": "string",
                    "description": "A 3-5 sentence neutral summary of the section.",
                },
            },
            "required": ["claims", "relations", "summary"],
        },
    },
}


class LocalAgent:
    def __init__(self, llm: Optional[LLMClient] = None, model: Optional[str] = None):
        # Extraction is reasoning-heavy; default to the strong reasoning model.
        self.llm = llm or get_llm()
        self.model = model or get_settings().groq_model_reasoning

    def extract(self, section: Section) -> SectionExtract:
        prompt = PROMPT_TEMPLATE.format(
            heading=section.heading,
            section_id=section.section_id,
            text=section.text_with_overlap or section.text,
        )
        # Output budget. Must fit under the model's per-minute token limit ALONGSIDE
        # the prompt (gpt-oss free tier TPM=8000). With salient-only extraction the
        # claim list stays modest, so ~3500 is plenty and leaves room for the prompt.
        max_tokens = 3500

        call = self.llm.call_tool(
            prompt,
            tools=[EXTRACT_TOOL],
            tool_choice="extract",
            system=SYSTEM_PROMPT,
            model=self.model,
            max_tokens=max_tokens,
        )
        args = call.arguments

        claims = []
        for i, c in enumerate(args.get("claims", [])):
            claims.append(ClaimCard(
                id=f"{section.section_id}-C{i+1}",
                subject_raw=str(c.get("subject", "")).strip(),
                predicate_raw=str(c.get("predicate", "")).strip(),
                value=c.get("value"),
                unit=c.get("unit"),
                qualifiers=c.get("qualifiers") or {},
                raw_sentence=str(c.get("raw_sentence", "")).strip(),
                provenance=section.section_id,
            ))

        relations = []
        for i, r in enumerate(args.get("relations", [])):
            relations.append(OrderingRelation(
                id=f"{section.section_id}-R{i+1}",
                relation=str(r.get("relation", "BEFORE")).strip() or "BEFORE",
                from_event=str(r.get("from_event", "")).strip(),
                to_event=str(r.get("to_event", "")).strip(),
                provenance=section.section_id,
            ))

        return SectionExtract(
            section_id=section.section_id,
            summary=str(args.get("summary", "")).strip(),
            claims=claims,
            relations=relations,
        )
