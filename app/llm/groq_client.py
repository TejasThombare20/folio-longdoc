"""Backward-compatible shim.

The Groq adapter moved to ``app.llm.providers.groq`` and the class was renamed
``GroqClient`` -> ``GroqProvider`` as part of the multi-provider refactor. Existing
call sites (scripts, verifiers) still import ``GroqClient`` from here, so we keep the
old name pointing at the new implementation.
"""

from __future__ import annotations

from app.llm.providers.groq import GroqProvider

# Old name, same class.
GroqClient = GroqProvider

__all__ = ["GroqProvider", "GroqClient"]
