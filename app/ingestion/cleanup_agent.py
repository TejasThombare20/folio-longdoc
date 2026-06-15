"""Cleanup Agent — Component 3.2 of the Folio long-document pipeline.

Purpose
-------
Repair OCR damage using an LLM over SMALL batches (2-3 pages per call), so every
call stays tiny and parallelizable. Emits corrected text plus an auditable change
log — the change log is what makes corrections trustworthy in an audit setting.

Why this is its own stage
-------------------------
The OCR Agent (3.1) deliberately leaves noise in (ICICI -> ICIC!, rn -> m, stray ©
glyphs from cover icons). One corrupted character in an entity name files a claim
under a garbage entity, silently breaking contradiction detection downstream. This
agent fixes that, and logs every change so an auditor can review what was altered.

Batching honours the 128K constraint: a 2-3 page batch is a few thousand tokens,
far under the limit, and many batches run in parallel.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Optional

from app.ingestion.ocr_agent import PageText, TextSource
from app.llm.base import LLMClient
from app.llm.factory import get_llm

SYSTEM_PROMPT = (
    "You are a conservative OCR cleanup specialist for financial audit documents. "
    "Your guiding rule: WHEN IN DOUBT, LEAVE THE TEXT EXACTLY AS IT IS. It is far "
    "worse to corrupt correct text than to miss a typo.\n"
    "Fix ONLY clearly-broken OCR artifacts: character confusions in obviously "
    "damaged words (rn->m, 1->l/i, 0->O, ICIC!->ICICI), broken ligatures, and "
    "stray standalone icon glyphs left by graphics (a lone © ® ) ( on its own — "
    "DELETE these, never expand them into words like 'Copyright').\n"
    "NEVER do the following: change a valid brand or product name (e.g. InstaBIZ, "
    "iMobile, iLens are CORRECT — do not alter their casing), paraphrase, "
    "summarise, translate, reorder, or alter ANY numeric value, date, or amount.\n"
    "Return ONLY valid JSON. List each distinct change at most once."
)

PROMPT_TEMPLATE = """Repair OCR damage in the text below. Preserve every number, date, and entity name exactly (only fixing OCR corruption of them).

Return JSON with this exact shape:
{{
  "corrected_text": "<the full corrected text>",
  "changes": [
    {{"from": "<original>", "to": "<corrected>", "reason": "<short reason>"}}
  ]
}}

If nothing needs fixing, return the text unchanged with an empty "changes" list.

OCR TEXT (batch of pages {page_range}):
---
{text}
---"""


@dataclass
class Change:
    from_text: str
    to_text: str
    reason: str


@dataclass
class CleanedBatch:
    """Corrected output for one batch of pages (3.2 output shape)."""

    pages: list[int]                       # page numbers in this batch
    corrected_text: str
    changes: list[Change] = field(default_factory=list)
    used_llm: bool = True                  # False if the batch was skipped (e.g. empty)

    @property
    def page_range(self) -> str:
        if not self.pages:
            return "-"
        return f"{self.pages[0]}-{self.pages[-1]}" if len(self.pages) > 1 else str(self.pages[0])


class CleanupAgent:
    def __init__(self, llm: Optional[LLMClient] = None, batch_size: int = 3, model: Optional[str] = None):
        self.llm = llm or get_llm()
        self.batch_size = batch_size
        # Cleanup must be conservative — a weak model corrupts valid text (it
        # "fixes" real brand names like InstaBIZ). Default to the stronger 70B
        # reasoning model; callers may override.
        self.model = model

    @staticmethod
    def _batched(pages: list[PageText], size: int) -> Iterator[list[PageText]]:
        for i in range(0, len(pages), size):
            yield pages[i : i + size]

    @staticmethod
    def _needs_cleanup(batch: list[PageText]) -> bool:
        """Only pages that actually came from the OCR branch can carry OCR noise.

        Clean embedded-text-layer pages (340/341 of the ICICI report) are passed
        through untouched — running an LLM over them risks corrupting correct text
        for zero benefit, and wastes the free-tier token budget.
        """
        return any(p.source == TextSource.OCR for p in batch)

    def clean_batch(self, batch: list[PageText]) -> CleanedBatch:
        page_nums = [p.page for p in batch]
        combined = "\n\n".join(p.text for p in batch).strip()

        # Nothing to clean (e.g. an empty cover page) — skip the LLM entirely.
        if not combined:
            return CleanedBatch(pages=page_nums, corrected_text="", changes=[], used_llm=False)

        # No OCR-branch pages in this batch -> text is already clean, pass through.
        if not self._needs_cleanup(batch):
            return CleanedBatch(pages=page_nums, corrected_text=combined, changes=[], used_llm=False)

        prompt = PROMPT_TEMPLATE.format(
            page_range=f"{page_nums[0]}-{page_nums[-1]}" if len(page_nums) > 1 else str(page_nums[0]),
            text=combined,
        )
        # Cleanup echoes the full corrected text back as JSON, so output ~ input
        # size. Size the reservation to the batch (≈ chars/3 tokens, ×2 for the
        # JSON wrapper + change log, clamped). Over-reserving wastes the free-tier
        # TPM budget; under-reserving truncates the JSON.
        est_tokens = max(1024, min(8192, (len(combined) // 3) * 2))
        data = self.llm.complete_json(
            prompt, system=SYSTEM_PROMPT, model=self.model, max_tokens=est_tokens
        )

        # Deduplicate the change log — weak models emit the same fix many times.
        seen: set[tuple[str, str]] = set()
        changes: list[Change] = []
        for c in data.get("changes", []):
            key = (c.get("from", ""), c.get("to", ""))
            if key in seen:
                continue
            seen.add(key)
            changes.append(Change(from_text=key[0], to_text=key[1], reason=c.get("reason", "")))

        return CleanedBatch(
            pages=page_nums,
            corrected_text=data.get("corrected_text", combined),
            changes=changes,
            used_llm=True,
        )

    def clean(self, pages: Iterable[PageText]) -> Iterator[CleanedBatch]:
        """Clean an iterable of OCR pages, batch by batch (streaming)."""
        page_list = list(pages)
        for batch in self._batched(page_list, self.batch_size):
            yield self.clean_batch(batch)
