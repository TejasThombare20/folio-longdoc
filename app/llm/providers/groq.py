"""Groq provider — open-source models (Llama / gpt-oss) via the hosted Groq API.

Implements the ``LLMProvider`` interface. The API key is read from config (.env),
never hardcoded. All models served here are open-weight, honouring the assignment's
open-source-model constraint.

Features:
  - Multi-key failover on a DAILY (TPD) cap; per-minute (TPM) errors use retry/backoff
    honouring the server's suggested wait.
  - JSON mode + forced tool calls (fail-loud, no silent JSON fallback).
  - ``reasoning_effort`` for gpt-oss models (chain-of-thought tokens count against budget).
  - Exposes the last call's usage/key-index via ``last_usage`` so the BaseAgent
    template method can log token counts to ``llm_calls`` without re-plumbing.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Optional

from groq import Groq
from groq import APIStatusError, RateLimitError

from app.config import get_settings
from app.llm.base import LLMProvider, ToolCall, ToolCallError
from app.llm.registry import register


@dataclass
class Usage:
    """Token usage + which key served the last call (for llm_calls logging)."""

    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    api_key_index: Optional[int] = None
    model: Optional[str] = None
    latency_ms: Optional[int] = None


@register("groq")
class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(
        self,
        api_key: Optional[str] = None,
        default_model: Optional[str] = None,
        max_retries: int = 4,
    ):
        settings = get_settings()
        # One or more keys; we fail over to the next when one hits its daily cap.
        if api_key:
            keys = [api_key]
        else:
            keys = list(settings.groq_api_keys)
        if not keys:
            raise RuntimeError(
                "No Groq API key set. Add GROQ_API_KEYS (comma-separated) or "
                "GROQ_API_KEY to .env, or use the mock backend (LLM_BACKEND=mock)."
            )
        self._keys = keys
        self._key_idx = 0
        self._client = Groq(api_key=self._keys[0])
        self._default_model = default_model or settings.groq_model
        self._max_retries = max_retries
        # gpt-oss reasoning models emit chain-of-thought tokens that count against
        # the budget; "low" keeps them in check while staying strong on our tasks.
        self._reasoning_effort = settings.groq_reasoning_effort or os.getenv(
            "GROQ_REASONING_EFFORT", "low"
        )
        # Usage from the most recent call (read by BaseAgent for llm_calls logging).
        self.last_usage = Usage()

    def _extra_kwargs(self, model_name: str) -> dict:
        if "gpt-oss" in model_name:
            return {"reasoning_effort": self._reasoning_effort}
        return {}

    def _rotate_key(self) -> bool:
        """Advance to the next API key. Returns False if none remain."""
        if self._key_idx + 1 >= len(self._keys):
            return False
        self._key_idx += 1
        self._client = Groq(api_key=self._keys[self._key_idx])
        return True

    def _record_usage(self, resp, model_name: str, latency_ms: int) -> None:
        usage = getattr(resp, "usage", None)
        self.last_usage = Usage(
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            total_tokens=getattr(usage, "total_tokens", None),
            api_key_index=self._key_idx,
            model=model_name,
            latency_ms=latency_ms,
        )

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
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        model_name = model or self._default_model
        kwargs = dict(
            model=model_name,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **self._extra_kwargs(model_name),
        )
        if json_mode:
            # Groq supports OpenAI-style JSON mode — guarantees parseable output.
            kwargs["response_format"] = {"type": "json_object"}

        t0 = time.time()
        resp = self._with_retries(lambda: self._client.chat.completions.create(**kwargs))
        self._record_usage(resp, model_name, int((time.time() - t0) * 1000))
        return resp.choices[0].message.content or ""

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
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        # Force a specific tool when named, else let the model choose to call one.
        if tool_choice:
            choice: object = {"type": "function", "function": {"name": tool_choice}}
        else:
            choice = "required"  # must call SOME tool (fail-loud if it doesn't)

        model_name = model or self._default_model
        kwargs = dict(
            model=model_name,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools,
            tool_choice=choice,
            **self._extra_kwargs(model_name),
        )
        t0 = time.time()
        resp = self._with_retries(lambda: self._client.chat.completions.create(**kwargs))
        self._record_usage(resp, model_name, int((time.time() - t0) * 1000))
        message = resp.choices[0].message

        tool_calls = getattr(message, "tool_calls", None)
        if not tool_calls:
            raise ToolCallError(
                "Model did not emit a tool call. content="
                f"{(message.content or '')[:300]!r}"
            )

        call = tool_calls[0]
        try:
            args = json.loads(call.function.arguments)
        except (json.JSONDecodeError, TypeError) as exc:
            raise ToolCallError(
                f"Tool call arguments were not valid JSON: {call.function.arguments[:300]!r}"
            ) from exc

        return ToolCall(name=call.function.name, arguments=args)

    # ----- resilience ----------------------------------------------------

    def _with_retries(self, call):
        """Retry on rate limits / transient errors with backoff.

        The free tier enforces a tokens-per-minute cap; on a 341-page document we
        WILL hit it. Honour the server's suggested wait when present, else use
        exponential backoff.
        """
        last_exc = None
        for attempt in range(self._max_retries + 1):
            try:
                return call()
            except (RateLimitError, APIStatusError) as exc:
                last_exc = exc
                status = getattr(exc, "status_code", None)
                # A DAILY cap (TPD) won't clear within a retry window. Fail over to
                # the next API key if we have one; only then give up.
                if self._is_daily_limit(exc):
                    if self._rotate_key():
                        continue  # retry immediately on the fresh key
                    raise RuntimeError(
                        "All Groq API keys hit their DAILY token limit (TPD), resets in ~24h. "
                        "Add another key to GROQ_API_KEYS, use LLM_BACKEND=mock, or upgrade the tier."
                    ) from exc
                if status not in (429, 413, 500, 502, 503) and not isinstance(exc, RateLimitError):
                    raise
                if attempt == self._max_retries:
                    break
                wait = self._suggested_wait(exc) or (2 ** attempt)
                time.sleep(min(wait, 30))
        raise last_exc

    @staticmethod
    def _is_daily_limit(exc) -> bool:
        msg = str(getattr(exc, "message", "") or exc).lower()
        return "per day" in msg or "tpd" in msg

    @staticmethod
    def _suggested_wait(exc) -> Optional[float]:
        """Parse 'try again in 1.23s' from a Groq rate-limit message, if present."""
        msg = str(getattr(exc, "message", "") or exc)
        m = re.search(r"try again in ([\d.]+)s", msg)
        if m:
            return float(m.group(1)) + 0.5
        return None
