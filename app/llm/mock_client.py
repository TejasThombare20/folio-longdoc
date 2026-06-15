"""Deterministic mock LLM — lets the whole pipeline run offline, zero API calls.

Why a mock at all?
------------------
The flagship value of this system is in the *code* mechanisms and the agent
orchestration, not in any single model call. The mock lets us:
  - run + unit-test every agent deterministically (no network, no flakiness, no cost),
  - prove the pipeline wiring before spending Groq budget,
  - swap in real Groq by flipping LLM_BACKEND=groq.

How it works
------------
Agents register a handler keyed by a tag. A handler inspects the prompt and returns
a canned-but-correct response. If no handler matches, the mock raises — so a missing
mock is a loud failure, never a silent wrong answer.
"""

from __future__ import annotations

from typing import Callable, Optional

from app.llm.base import LLMClient, ToolCall, ToolCallError

# A text handler returns a response string if it recognises the prompt, else None.
Handler = Callable[[str, Optional[str]], Optional[str]]
# A tool handler returns a ToolCall if it recognises the prompt/tools, else None.
ToolHandler = Callable[[str, Optional[str], list[dict]], Optional[ToolCall]]


class MockLLMClient(LLMClient):
    def __init__(self) -> None:
        self._handlers: list[tuple[str, Handler]] = []
        self._tool_handlers: list[tuple[str, ToolHandler]] = []

    def register(self, tag: str, handler: Handler) -> None:
        """Register a text handler. `tag` is for debugging which handler fired."""
        self._handlers.append((tag, handler))

    def register_tool(self, tag: str, handler: ToolHandler) -> None:
        """Register a tool-call handler for the tool-calling path."""
        self._tool_handlers.append((tag, handler))

    def complete(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        temperature: float = 0.0,
        max_tokens: int = 2048,
        model: Optional[str] = None,
        json_mode: bool = False,
    ) -> str:
        for _tag, handler in self._handlers:
            out = handler(prompt, system)
            if out is not None:
                return out
        raise RuntimeError(
            "MockLLMClient: no registered handler matched this prompt. "
            "Register one for the agent under test, or use the Groq backend.\n"
            f"system={system!r}\nprompt[:200]={prompt[:200]!r}"
        )

    def call_tool(
        self,
        prompt: str,
        *,
        tools: list[dict],
        tool_choice: Optional[str] = None,
        system: Optional[str] = None,
        temperature: float = 0.0,
        max_tokens: int = 4096,
        model: Optional[str] = None,
    ) -> ToolCall:
        for _tag, handler in self._tool_handlers:
            out = handler(prompt, system, tools)
            if out is not None:
                return out
        raise ToolCallError(
            "MockLLMClient: no registered tool handler matched this prompt.\n"
            f"system={system!r}\ntools={[t.get('function',{}).get('name') for t in tools]}\n"
            f"prompt[:200]={prompt[:200]!r}"
        )


# --- Self-registration ----------------------------------------------------
# Build the mock with all agent handlers pre-attached so LLM_BACKEND=mock yields a
# fully working offline pipeline out of the box.
def _build_mock() -> "MockLLMClient":
    from app.llm.mock_handlers import register_all

    client = MockLLMClient()
    register_all(client)
    return client


from app.llm.registry import register as _register  # noqa: E402

_register("mock", _build_mock)
