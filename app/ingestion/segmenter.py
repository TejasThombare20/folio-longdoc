"""Segmenter (3.3) — split structured Markdown into logical sections.

Pure code, no LLM, no RAG. Operates on the Markdown produced by the converter,
so it splits on EXPLICIT structure (markdown headings, tables) rather than
guessing from font sizes or ALL-CAPS (which is brittle and document-specific).

Chunking rules
--------------
1. Primary split — heading-based: a markdown heading (#, ##, ###, ...) starts a
   new section. This is the main "section end" signal.
2. Bold-as-heading fallback: a line that is ENTIRELY bold (**Line**) and short is
   treated as a pseudo-heading, for content that lacks real headings.
3. Table-safe: markdown tables (| col | col |) are never split internally; a table
   stays whole inside its section.
4. Large-section overflow: a section exceeding the token budget is sub-split at
   paragraph/sentence boundaries (a FALLBACK, not the primary mechanism). Tables
   are still kept intact across the overflow split.
5. Tiny-section merge: a section below a minimum size is merged into the next one
   (absorbs stray one-line "headings" like a signatory name Marker over-promoted).
6. Overlap: each section carries ~OVERLAP_PCT of tokens from the previous and next
   section so a fact straddling a boundary is not lost.

Token budget is chosen for DOWNSTREAM EXTRACTION QUALITY, not the 128K ceiling: an
open-source extraction model reasons better over focused chunks. Default ~8K tokens.

Output: a list of Section objects, each carrying section_id, heading, page range
(when known), text (with overlap), and token_count — the provenance backbone every
downstream claim references.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Optional

# ---- tunables (sized for an open-source extraction LLM, not the 128K limit) ----
TARGET_TOKENS = 8000        # overflow threshold; sections above this are sub-split
MIN_SECTION_CHARS = 100     # below this -> merge into next section
OVERLAP_PCT = 0.125         # ~12.5% token overlap carried on BOTH ends
CHARS_PER_TOKEN = 4         # rough token estimate (no tokenizer dependency)

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
BOLD_LINE_RE = re.compile(r"^\*\*(.+?)\*\*$")
TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")


def est_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


@dataclass
class Section:
    section_id: str
    heading: str
    level: int                       # heading depth (1=#, ...); 0 for fallback/preamble
    text: str                        # core section text (no overlap)
    token_count: int
    pages: str = ""                  # filled if page markers are available
    text_with_overlap: str = ""      # core + neighbour overlap (what the LLM sees)

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------
# Block-level parsing: a "block" is a heading line, a table (multi-line), or a
# paragraph. Keeping tables as single blocks is what makes splitting table-safe.
# --------------------------------------------------------------------------

@dataclass
class _Block:
    kind: str                        # "heading" | "table" | "para"
    text: str
    level: int = 0
    heading_text: str = ""


def _parse_blocks(markdown: str) -> list[_Block]:
    lines = markdown.splitlines()
    blocks: list[_Block] = []
    i = 0
    n = len(lines)
    para_buf: list[str] = []

    def flush_para():
        if para_buf:
            txt = "\n".join(para_buf).strip()
            if txt:
                blocks.append(_Block(kind="para", text=txt))
            para_buf.clear()

    while i < n:
        line = lines[i]

        # Heading
        m = HEADING_RE.match(line)
        if m:
            flush_para()
            level = len(m.group(1))
            blocks.append(_Block(kind="heading", text=line, level=level,
                                 heading_text=m.group(2).strip(" *")))
            i += 1
            continue

        # Bold-only line -> pseudo heading (fallback) when short
        bm = BOLD_LINE_RE.match(line.strip())
        if bm and len(bm.group(1)) <= 80:
            flush_para()
            blocks.append(_Block(kind="heading", text=line, level=0,
                                 heading_text=bm.group(1).strip()))
            i += 1
            continue

        # Table: consecutive | ... | rows kept as ONE block (never split inside)
        if TABLE_ROW_RE.match(line):
            flush_para()
            tbl = []
            while i < n and TABLE_ROW_RE.match(lines[i]):
                tbl.append(lines[i])
                i += 1
            blocks.append(_Block(kind="table", text="\n".join(tbl)))
            continue

        # Blank line ends a paragraph
        if not line.strip():
            flush_para()
            i += 1
            continue

        para_buf.append(line)
        i += 1

    flush_para()
    return blocks


class Segmenter:
    def __init__(
        self,
        target_tokens: int = TARGET_TOKENS,
        min_section_chars: int = MIN_SECTION_CHARS,
        overlap_pct: float = OVERLAP_PCT,
    ):
        self.target_tokens = target_tokens
        self.min_section_chars = min_section_chars
        self.overlap_pct = overlap_pct

    # ---- step 1+2: group blocks into heading-bounded raw sections ----------

    def _raw_sections(self, blocks: list[_Block]) -> list[tuple[str, int, str]]:
        """Return [(heading, level, body_text)] split at heading blocks."""
        sections: list[tuple[str, int, list[str]]] = []
        # preamble before the first heading
        cur_head, cur_level, cur_body = "(preamble)", 0, []
        for b in blocks:
            if b.kind == "heading":
                if cur_body or cur_head != "(preamble)":
                    sections.append((cur_head, cur_level, cur_body))
                cur_head, cur_level, cur_body = b.heading_text, b.level, []
            else:
                cur_body.append(b.text)
        sections.append((cur_head, cur_level, cur_body))
        # drop an empty preamble
        out = [(h, lvl, "\n\n".join(body).strip()) for h, lvl, body in sections]
        return [(h, lvl, body) for (h, lvl, body) in out if body or h != "(preamble)"]

    # ---- step 4: overflow split (table-safe) -------------------------------

    def _split_oversized(self, heading: str, level: int, body: str) -> list[tuple[str, int, str]]:
        if est_tokens(body) <= self.target_tokens:
            return [(heading, level, body)]

        # Split on paragraph boundaries, keeping tables whole, packing up to budget.
        parts = re.split(r"\n\n+", body)
        chunks: list[str] = []
        buf: list[str] = []
        buf_tokens = 0
        for part in parts:
            pt = est_tokens(part)
            if buf and buf_tokens + pt > self.target_tokens:
                chunks.append("\n\n".join(buf))
                buf, buf_tokens = [], 0
            buf.append(part)
            buf_tokens += pt
        if buf:
            chunks.append("\n\n".join(buf))

        if len(chunks) == 1:
            return [(heading, level, chunks[0])]
        return [(f"{heading} (part {i+1}/{len(chunks)})", level, c) for i, c in enumerate(chunks)]

    # ---- step 5: tiny-section merge ----------------------------------------

    def _merge_tiny(self, secs: list[tuple[str, int, str]]) -> list[tuple[str, int, str]]:
        out: list[tuple[str, int, str]] = []
        carry_head: Optional[str] = None
        for head, level, body in secs:
            if len(body) < self.min_section_chars:
                # carry this heading down into the next section
                carry_head = f"{carry_head} / {head}" if carry_head else head
                continue
            if carry_head:
                head = f"{carry_head} / {head}"
                carry_head = None
            out.append((head, level, body))
        if carry_head and out:  # trailing tiny heading -> append to last
            h, l, b = out[-1]
            out[-1] = (f"{h} / {carry_head}", l, b)
        elif carry_head:
            out.append((carry_head, 0, ""))
        return out

    # ---- step 6: overlap ----------------------------------------------------

    def _overlap_text(self, text: str, from_end: bool) -> str:
        n_tokens = int(est_tokens(text) * self.overlap_pct)
        n_chars = n_tokens * CHARS_PER_TOKEN
        if n_chars <= 0:
            return ""
        return text[-n_chars:] if from_end else text[:n_chars]

    # ---- public -------------------------------------------------------------

    def segment(self, markdown: str) -> list[Section]:
        blocks = _parse_blocks(markdown)
        raw = self._raw_sections(blocks)
        raw = self._merge_tiny(raw)

        expanded: list[tuple[str, int, str]] = []
        for head, level, body in raw:
            expanded.extend(self._split_oversized(head, level, body))

        sections: list[Section] = []
        for idx, (head, level, body) in enumerate(expanded):
            sections.append(Section(
                section_id=f"S{idx+1:03d}",
                heading=head,
                level=level,
                text=body,
                token_count=est_tokens(body),
            ))

        # add overlap from neighbours (both ends)
        for i, sec in enumerate(sections):
            prev_tail = self._overlap_text(sections[i-1].text, from_end=True) if i > 0 else ""
            next_head = self._overlap_text(sections[i+1].text, from_end=False) if i < len(sections)-1 else ""
            parts = []
            if prev_tail:
                parts.append(f"[…context from previous section…]\n{prev_tail}")
            parts.append(sec.text)
            if next_head:
                parts.append(f"[…context from next section…]\n{next_head}")
            sec.text_with_overlap = "\n\n".join(parts)

        return sections
