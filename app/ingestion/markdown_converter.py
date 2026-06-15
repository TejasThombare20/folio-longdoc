"""Markdown Converter — PDF -> structured Markdown, with a disk cache.

Why markdown first
------------------
Markdown is the right intermediate representation for chunking: heading levels
(#, ##, ###) and tables (| col | col |) become EXPLICIT, reliable structure.
That lets the Segmenter split on real headings instead of guessing from font
sizes or ALL-CAPS (which is brittle and document-specific).

Converter choice
----------------
We use **Marker** (datalab) rather than MarkItDown. On the real ICICI report,
MarkItDown produced ZERO markdown headings (it flattens headings to plain text),
so heading-based splitting had nothing to split on. Marker recovers real headings
AND clean markdown tables — at the cost of being slow on CPU (~30-90s/page).

Because conversion is slow, it is a deliberate ONE-TIME cost: results are cached
to disk (cache/markdown/<pdf-stem>__p<first>-<last>.md). Re-runs read the cache
instantly. This matches the architecture's "expensive one-time ingestion,
amortised over every query" tradeoff.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.config import PROJECT_ROOT

CACHE_DIR = PROJECT_ROOT / "cache" / "markdown"


@dataclass
class ConversionResult:
    pdf_path: str
    first_page: int
    last_page: int
    markdown: str
    cache_path: str
    from_cache: bool


class MarkdownConverter:
    """Convert a PDF (or page range) to markdown, caching to disk.

    Marker's models are heavy to load, so they are created lazily and reused
    across calls on the same instance.
    """

    def __init__(self, cache_dir: Path = CACHE_DIR):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._models = None  # lazy Marker model dict (heavy; load once, reuse)

    # ----- cache key -----------------------------------------------------

    def _cache_path(self, pdf_path: str, first_page: int, last_page: int) -> Path:
        stem = Path(pdf_path).stem.replace(" ", "_")
        return self.cache_dir / f"{stem}__p{first_page}-{last_page}.md"

    # ----- marker (lazy) -------------------------------------------------

    def _get_converter(self, page_range: Optional[list[int]]):
        """Build a Marker PdfConverter (loads models once).

        page_range must be a list of 0-based page indices (Marker validates
        max(page_range) < page_count). Passing a raw string breaks Marker.
        """
        from marker.converters.pdf import PdfConverter
        from marker.models import create_model_dict

        config = {"output_format": "markdown"}
        if page_range is not None:
            config["page_range"] = page_range
        if self._models is None:
            self._models = create_model_dict()
        return PdfConverter(artifact_dict=self._models, config=config)

    # ----- public API ----------------------------------------------------

    def convert(
        self,
        pdf_path: str,
        first_page: int = 1,
        last_page: Optional[int] = None,
        use_cache: bool = True,
    ) -> ConversionResult:
        """Convert [first_page, last_page] (1-based, inclusive) to markdown.

        Reads from the disk cache when available unless use_cache=False.
        """
        import fitz  # to resolve last_page and validate range

        with fitz.open(pdf_path) as doc:
            total = doc.page_count
        last = total if last_page is None else min(last_page, total)

        cache_path = self._cache_path(pdf_path, first_page, last)
        if use_cache and cache_path.exists():
            return ConversionResult(
                pdf_path=pdf_path,
                first_page=first_page,
                last_page=last,
                markdown=cache_path.read_text(encoding="utf-8"),
                cache_path=str(cache_path),
                from_cache=True,
            )

        # Marker uses 0-based page indices; pass an explicit list of indices.
        page_indices = list(range(first_page - 1, last))
        from marker.output import text_from_rendered

        converter = self._get_converter(page_indices)
        rendered = converter(pdf_path)
        markdown, _meta, _images = text_from_rendered(rendered)

        cache_path.write_text(markdown, encoding="utf-8")
        return ConversionResult(
            pdf_path=pdf_path,
            first_page=first_page,
            last_page=last,
            markdown=markdown,
            cache_path=str(cache_path),
            from_cache=False,
        )
