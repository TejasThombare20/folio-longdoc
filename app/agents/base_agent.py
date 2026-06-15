"""BaseAgent — Template Method for LLM agents.

``run()`` fixes the skeleton every agent shares — build the prompt, call the model,
parse the result — while subclasses fill in the specifics. Logging to ``llm_calls`` is
centralized one level down: the agent is handed a ``LoggingLLMProvider`` (via
``PipelineContext.agent_llm``), so each ``complete``/``call_tool`` is recorded
automatically. Subclasses therefore implement only ``build_prompt`` and ``parse``.
"""

from __future__ import annotations

import abc
from typing import Any, Optional

from app.llm.base import LLMProvider
from app.llm.factory import get_llm


class BaseAgent(abc.ABC):
    #: System prompt; subclasses override.
    system: Optional[str] = None
    #: Optional model override; falls back to the provider default.
    model: Optional[str] = None

    def __init__(self, llm: Optional[LLMProvider] = None, model: Optional[str] = None):
        self.llm = llm or get_llm()
        if model is not None:
            self.model = model

    @abc.abstractmethod
    def build_prompt(self, *args: Any, **kwargs: Any) -> str:
        """Render the user prompt from the agent's inputs."""

    @abc.abstractmethod
    def parse(self, raw: str) -> Any:
        """Turn the model's raw output into the agent's typed result."""

    def run(self, *args: Any, max_tokens: int = 2048, **kwargs: Any) -> Any:
        """Template method: build_prompt → call_llm → parse (logging is in the provider)."""
        prompt = self.build_prompt(*args, **kwargs)
        raw = self.llm.complete(prompt, system=self.system, model=self.model, max_tokens=max_tokens)
        return self.parse(raw)
