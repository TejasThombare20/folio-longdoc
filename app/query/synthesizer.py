"""Synthesizer (the adaptation layer) — the final agent.

Every answering path gathers EVIDENCE (a digest summary, a few raw sections, or a
contradiction report). The Synthesizer takes the user's question plus that evidence
and produces the final grounded answer WITH CITATIONS. It is the single place where
the system speaks to the user, so all paths share one consistent answer style.

Domain-general: no assumptions about the document. Strictly grounded — it answers
only from the evidence blocks it is given, and cites them by their labels.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.config import get_settings
from app.llm.base import LLMClient
from app.llm.factory import get_llm


@dataclass
class Evidence:
    label: str       # citation handle, e.g. "S09" or "DIGEST" or "CONTRADICTIONS"
    text: str


SYSTEM_PROMPT = """You are the final answer synthesizer for a document-intelligence system. You are given a user question and a set of EVIDENCE blocks, each tagged with a source label. Produce a clear, well-structured answer.

Rules:
- Use ONLY the evidence provided. Do not add facts that are not in it.
- Cite the source label in square brackets after each fact you use, e.g. "[S09]".
- If the evidence is insufficient to answer fully, say what is missing.
- Be concise and factual. Make no assumptions about the document's domain.
- For comparison questions, structure the answer so the differences are clear.
- For contradiction questions, state each confirmed contradiction and, separately, the benign/explained cases."""


class Synthesizer:
    def __init__(self, llm: Optional[LLMClient] = None, model: Optional[str] = None):
        # Final synthesis benefits from strong reasoning/writing; default to it.
        self.llm = llm or get_llm()
        self.model = model or get_settings().groq_model_reasoning

    def synthesize(self, query: str, route: str, evidence: list[Evidence],
                   max_tokens: int = 900) -> str:
        blocks = "\n\n".join(f"[{e.label}]\n{e.text}" for e in evidence) or "(no evidence)"
        prompt = (
            f"USER QUESTION: {query}\n"
            f"(answering path: {route})\n\n"
            f"EVIDENCE:\n{blocks}\n\n"
            f"Write the final answer, citing source labels in [brackets]."
        )
        return self.llm.complete(prompt, system=SYSTEM_PROMPT,
                                 model=self.model, max_tokens=max_tokens).strip()
