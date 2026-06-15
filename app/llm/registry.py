"""Provider registry — name -> builder (Registry pattern).

Providers self-register via the ``@register("name")`` decorator (on the provider
class, or on a zero-arg builder function). The factory looks providers up here, so a
new provider is added by importing its module — never by editing the factory.

A "builder" is any zero-argument callable that returns an ``LLMProvider`` instance:
a provider class works directly (``Cls()``); the mock registers a function so it can
attach its handlers before returning.
"""

from __future__ import annotations

from typing import Callable, Dict, Union

from app.llm.base import LLMProvider

Builder = Callable[[], LLMProvider]

_BUILDERS: Dict[str, Builder] = {}


def register(name: str, builder: Union[Builder, None] = None):
    """Register a provider builder under ``name``.

    Usable two ways:
        @register("groq")            # decorate the provider class
        class GroqProvider(...): ...

        register("mock", _build_mock)  # explicit builder
    """
    key = name.lower()

    if builder is not None:
        _BUILDERS[key] = builder
        return builder

    def _decorator(obj: Builder) -> Builder:
        _BUILDERS[key] = obj
        return obj

    return _decorator


def _load_builtins() -> None:
    """Import the bundled providers so their @register decorators run."""
    # Imported for side effects (registration). Kept lazy to avoid import cycles
    # and to skip pulling the Groq SDK when only the mock is used.
    from app.llm import mock_client  # noqa: F401  (registers "mock")

    try:
        from app.llm.providers import groq  # noqa: F401  (registers "groq")
    except Exception:
        # The Groq SDK may be absent in a mock-only environment; that's fine.
        pass


def create(name: str) -> LLMProvider:
    """Instantiate the provider registered under ``name`` (fail-loud if unknown)."""
    key = name.lower()
    if key not in _BUILDERS:
        _load_builtins()
    if key not in _BUILDERS:
        available = ", ".join(sorted(_BUILDERS)) or "(none)"
        raise ValueError(
            f"Unknown LLM provider {name!r}. Registered: {available}. "
            "Import the provider module or check LLM_BACKEND."
        )
    return _BUILDERS[key]()


def registered_names() -> list[str]:
    _load_builtins()
    return sorted(_BUILDERS)
