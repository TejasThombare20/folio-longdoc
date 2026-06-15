"""LLM factory — returns the configured provider (Factory + Singleton-ish).

Agents call ``get_llm()`` and get whichever provider ``LLM_BACKEND`` names (the real
Groq adapter or the deterministic mock). One switch, whole system follows. Instances
are memoized per provider name (lru_cache) so clients — and their key rotation /
cached SDK connections — are reused across the process.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Optional

from app.config import get_settings
from app.llm import registry
from app.llm.base import LLMProvider


@lru_cache(maxsize=None)
def get_provider(name: Optional[str] = None) -> LLMProvider:
    """Return the provider named ``name`` (defaults to LLM_BACKEND from config)."""
    resolved = (name or get_settings().llm_backend).lower()
    return registry.create(resolved)


def get_llm() -> LLMProvider:
    """Backward-compatible accessor — the configured default provider."""
    return get_provider()
