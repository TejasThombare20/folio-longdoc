"""OCR Agent — Component 3.1 of the Folio long-document pipeline.

Purpose
-------
Convert a scanned / digital PDF into machine-readable text, one record per page,
with the page number attached. This is the first stage of ingestion: nothing
downstream can run on raw page images.

Hybrid strategy (decided after probing the real ICICI report)
-------------------------------------------------------------
The target document is a 341-page financial report. 340/341 pages already carry a
clean embedded text layer; only the graphic cover (page 1) is image-only. So a
"force OCR on every page" approach would be slower *and* lower quality than simply
reading the text layer where it exists.

The agent therefore routes per page:

    1. Extract the embedded text layer (PyMuPDF).
    2. If that text is empty or suspiciously short, render the page to an image
       and run Tesseract OCR (pytesseract) as a fallback.
    3. Emit {page, text, source, char_count}.

This honours the assignment's "must handle OCR noise" requirement (the OCR branch
is real and exercised) while staying efficient on born-digital documents. Drop in
a genuinely scanned PDF and the OCR branch carries every page automatically.

Deliberately NOT this component's job
-------------------------------------
Fixing OCR noise (ICICI -> ICIC!, rn -> m, stray icon glyphs) belongs to the
Cleanup Agent (3.2). Keeping that separate keeps each stage testable in isolation.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from enum import Enum
from typing import Iterator, Optional

import fitz  # PyMuPDF
import pytesseract
from PIL import Image
import io


class TextSource(str, Enum):
    """Which branch produced a page's text."""

    TEXT_LAYER = "text_layer"  # embedded text extracted directly (fast, accurate)
    OCR = "ocr"                # rendered to image + Tesseract (fallback for scans)
    EMPTY = "empty"            # no text recoverable by either path (e.g. pure graphic)


@dataclass
class PageText:
    """One page's extracted text, matching the design's output shape (3.1)."""

    page: int                 # 1-based page number, carried as provenance downstream
    text: str
    source: TextSource
    char_count: int

    def to_dict(self) -> dict:
        d = asdict(self)
        d["source"] = self.source.value
        return d


class OCRAgent:
    """Per-page hybrid text extractor.

    Parameters
    ----------
    min_text_layer_chars:
        If the embedded text layer yields fewer than this many non-whitespace
        characters, the page is treated as image-only and sent to the OCR branch.
        100 was chosen from the ICICI probe: real content pages had 1,900-4,800
        chars; the only sub-100 page was the empty cover.
    ocr_dpi:
        Render resolution for the OCR fallback. 300 DPI is the design's stated
        scan resolution and what Tesseract performs best on.
    ocr_lang:
        Tesseract language pack(s), e.g. "eng".
    """

    def __init__(
        self,
        min_text_layer_chars: int = 100,
        ocr_dpi: int = 300,
        ocr_lang: str = "eng",
    ) -> None:
        self.min_text_layer_chars = min_text_layer_chars
        self.ocr_dpi = ocr_dpi
        self.ocr_lang = ocr_lang

    # ----- single page ---------------------------------------------------

    def _extract_text_layer(self, page: "fitz.Page") -> str:
        """Pull the embedded text layer for one page."""
        return page.get_text("text") or ""

    def _ocr_page(self, page: "fitz.Page") -> str:
        """Render a page to an image and OCR it with Tesseract."""
        # zoom = dpi / 72 (PDF user space is 72 dpi)
        zoom = self.ocr_dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix)
        image = Image.open(io.BytesIO(pix.tobytes("png")))
        return pytesseract.image_to_string(image, lang=self.ocr_lang)

    def process_page(self, page: "fitz.Page", page_number: int) -> PageText:
        """Extract text for a single page using the hybrid strategy."""
        layer_text = self._extract_text_layer(page).strip()

        if len(layer_text) >= self.min_text_layer_chars:
            return PageText(
                page=page_number,
                text=layer_text,
                source=TextSource.TEXT_LAYER,
                char_count=len(layer_text),
            )

        # Text layer is empty/too short -> OCR fallback.
        ocr_text = self._ocr_page(page).strip()
        if ocr_text:
            return PageText(
                page=page_number,
                text=ocr_text,
                source=TextSource.OCR,
                char_count=len(ocr_text),
            )

        # Neither path recovered anything (pure graphic page).
        return PageText(
            page=page_number,
            text="",
            source=TextSource.EMPTY,
            char_count=0,
        )

    # ----- whole document ------------------------------------------------

    def process(
        self,
        pdf_path: str,
        first_page: int = 1,
        last_page: Optional[int] = None,
    ) -> Iterator[PageText]:
        """Yield a PageText for each page in [first_page, last_page].

        Streaming (an iterator) keeps memory flat on a 341-page document — we never
        hold all pages in memory at once, and each page is independently downstream.
        """
        with fitz.open(pdf_path) as doc:
            total = doc.page_count
            end = total if last_page is None else min(last_page, total)
            for idx in range(first_page - 1, end):  # fitz is 0-based
                yield self.process_page(doc[idx], page_number=idx + 1)
