"""LLM client abstraction.

Every agent (Cleanup, Resolution, Vocabulary, Judge, Router) depends ONLY on this
interface — never on the Groq SDK directly. That keeps the open-source-model
constraint swappable: change the backend in one place and every agent follows.

Methods:
  - complete(...)      -> free-form text
  - complete_json(...) -> parsed dict (forgiving extractor for prose-wrapped JSON)
  - call_tool(...)     -> the model must respond with a TOOL CALL; we return the
                          parsed arguments. This is the structured-extraction path
                          used by agents like the Local Agent (fact extraction).
"""

from __future__ import annotations

import abc
import json
import re
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class ToolCall:
    """A single tool call the model emitted, with parsed arguments."""

    name: str
    arguments: dict


def coerce_bool(value, default: bool = False) -> bool:
    """Coerce a possibly-stringified boolean from a weak model's tool args."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1"}
    if value is None:
        return default
    return bool(value)


def coerce_optional_str(value) -> Optional[str]:
    """Coerce a possibly-stringified null ('null'/'none'/'') to a real None."""
    if value is None:
        return None
    if isinstance(value, str) and value.strip().lower() in {"null", "none", ""}:
        return None
    return str(value)


class ToolCallError(RuntimeError):
    """Raised when the model fails to produce a valid tool call (fail-loud policy)."""


class LLMProvider(abc.ABC):
    """Minimal interface shared by every provider (Groq adapter, deterministic mock).

    Agents depend ONLY on this interface — never on a vendor SDK directly — so the
    open-source-model constraint stays swappable: change the backend in one place
    (config + factory) and every agent follows. ``LLMClient`` is kept as a
    backward-compatible alias for the many call sites that predate the rename.
    """

    @abc.abstractmethod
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
        """Return the model's text completion for a single prompt.

        json_mode: when True, ask the backend to constrain output to valid JSON
        (Groq's response_format). Backends that can't honour it ignore it; the
        extractor below is the safety net either way.
        """
        raise NotImplementedError

    @abc.abstractmethod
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
        """Force the model to respond with a tool call; return the parsed call.

        `tools` is a list of OpenAI-style tool schemas. `tool_choice` may name a
        specific tool the model MUST call. Raises ToolCallError if the model fails
        to emit a valid tool call (fail-loud — no silent JSON fallback).
        """
        raise NotImplementedError

    def complete_json(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        temperature: float = 0.0,
        max_tokens: int = 4096,
        model: Optional[str] = None,
    ) -> Any:
        """Return parsed JSON from the model's completion.

        Uses the backend's JSON mode when available, and is robust to models that
        wrap JSON in ```json fences or surrounding prose.
        """
        raw = self.complete(
            prompt,
            system=system,
            temperature=temperature,
            max_tokens=max_tokens,
            model=model,
            json_mode=True,
        )
        return extract_json(raw)


# Backward-compatible alias: the interface was renamed LLMClient -> LLMProvider.
LLMClient = LLMProvider


def extract_json(text: str) -> Any:
    """Best-effort extraction of a JSON object/array from model output."""
    text = text.strip()

    # 1. Direct parse.
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 2. Strip ```json ... ``` or ``` ... ``` fences.
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        try:
            return json.loads(fence.group(1).strip())
        except json.JSONDecodeError:
            pass

    # 3. Grab the outermost {...} or [...] span.
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = text.find(open_ch)
        end = text.rfind(close_ch)
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue

    raise ValueError(f"Could not extract JSON from model output:\n{text[:500]}")
