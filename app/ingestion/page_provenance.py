"""Page provenance (integration gap #3) — recover page numbers for sections.

Marker's plain markdown has no inline page numbers, but it leaves image references of
the form ``_page_<N>_<...>`` at the place each figure/asset occurred. Those give us a
sparse map of "character offset → page number" through the document, which is enough to
stamp each section with the page (or page range) it falls in.

Best-effort and code-only: if a section's text can't be located (or the document has no
page markers at all), its ``pages`` is left empty rather than guessed.
"""

from __future__ import annotations

import re

from app.ingestion.segmenter import Section

_PAGE_MARKER_RE = re.compile(r"_page_(\d+)_")


def _collapse_ws(text: str) -> tuple[str, list[int]]:
    """Collapse runs of whitespace to a single space; map collapsed idx -> original idx."""
    out: list[str] = []
    idx_map: list[int] = []
    prev_space = False
    for i, ch in enumerate(text):
        if ch.isspace():
            if prev_space:
                continue
            out.append(" ")
            idx_map.append(i)
            prev_space = True
        else:
            out.append(ch)
            idx_map.append(i)
            prev_space = False
    return "".join(out), idx_map


def assign_pages(markdown: str, sections: list[Section]) -> int:
    """Stamp ``section.pages`` for each section in place. Returns sections stamped."""
    markers = [(m.start(), int(m.group(1))) for m in _PAGE_MARKER_RE.finditer(markdown)]
    if not markers:
        return 0

    collapsed, idx_map = _collapse_ws(markdown)

    def page_at(original_offset: int) -> int | None:
        page = None
        for off, pg in markers:
            if off <= original_offset:
                page = pg
            else:
                break
        return page

    def locate(snippet: str) -> int | None:
        snip, _ = _collapse_ws(snippet)
        snip = snip.strip()[:80]
        if not snip:
            return None
        pos = collapsed.find(snip)
        if pos < 0:
            return None
        return idx_map[pos]

    stamped = 0
    for sec in sections:
        body = sec.text.strip()
        if not body:
            continue
        start_off = locate(body[:80])
        end_off = locate(body[-80:]) if len(body) > 80 else start_off
        if start_off is None:
            continue
        p1 = page_at(start_off)
        p2 = page_at(end_off) if end_off is not None else p1
        if p1 is None:
            continue
        if p2 and p2 != p1:
            sec.pages = f"{p1}-{p2}"
        else:
            sec.pages = str(p1)
        stamped += 1
    return stamped
