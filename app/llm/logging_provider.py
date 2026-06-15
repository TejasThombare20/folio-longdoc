"""LoggingLLMProvider — a Decorator that records every call to ``llm_calls``.

Wraps any ``LLMProvider`` and, on each ``complete``/``call_tool``, writes one
``llm_calls`` row (request, response, tokens, latency, key index, status) bound to a
document/step/agent. This is how the audit + cost trail is captured WITHOUT touching
the existing agents: a pipeline step passes ``ctx.agent_llm("local_agent")`` as the
agent's ``llm=`` and every call it makes is logged automatically.

Token usage / key index / latency are read from the wrapped provider's ``last_usage``
when present (the Groq provider exposes it); the mock simply logs nulls.
"""

from __future__ import annotations

import uuid
from typing import Optional

from app.llm.base import LLMProvider, ToolCall
from app.repositories.llm_call_repo import LLMCallRepository


class LoggingLLMProvider(LLMProvider):
    def __init__(
        self,
        inner: LLMProvider,
        repo: LLMCallRepository,
        *,
        document_id: Optional[uuid.UUID],
        step_name: Optional[str],
        agent: str,
        provider_name: str,
    ):
        self._inner = inner
        self._repo = repo
        self._document_id = document_id
        self._step_name = step_name
        self._agent = agent
        self._provider_name = provider_name

    def _usage(self) -> dict:
        u = getattr(self._inner, "last_usage", None)
        if u is None:
            return {}
        return {
            "prompt_tokens": getattr(u, "prompt_tokens", None),
            "completion_tokens": getattr(u, "completion_tokens", None),
            "total_tokens": getattr(u, "total_tokens", None),
            "latency_ms": getattr(u, "latency_ms", None),
            "api_key_index": getattr(u, "api_key_index", None),
            "model": getattr(u, "model", None),
        }

    def _log(self, *, request: dict, response: Optional[dict], model: Optional[str],
             status: str, error: Optional[str]) -> None:
        usage = self._usage()
        self._repo.record(
            document_id=self._document_id,
            step_name=self._step_name,
            agent=self._agent,
            provider=self._provider_name,
            model=model or usage.get("model"),
            request=request,
            response=response,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens"),
            latency_ms=usage.get("latency_ms"),
            api_key_index=usage.get("api_key_index"),
            status=status,
            error=error,
        )

    def complete(self, prompt, *, system=None, temperature=0.0, max_tokens=2048,
                 model=None, json_mode=False) -> str:
        request = {
            "system": system, "prompt": prompt,
            "params": {"temperature": temperature, "max_tokens": max_tokens,
                       "json_mode": json_mode, "model": model},
        }
        try:
            out = self._inner.complete(
                prompt, system=system, temperature=temperature, max_tokens=max_tokens,
                model=model, json_mode=json_mode,
            )
        except Exception as exc:
            self._log(request=request, response=None, model=model, status="error", error=repr(exc))
            raise
        self._log(request=request, response={"content": out}, model=model, status="ok", error=None)
        return out

    def call_tool(self, prompt, *, tools, tool_choice=None, system=None, temperature=0.0,
                  max_tokens=4096, model=None) -> ToolCall:
        request = {
            "system": system, "prompt": prompt, "tools": tools, "tool_choice": tool_choice,
            "params": {"temperature": temperature, "max_tokens": max_tokens, "model": model},
        }
        try:
            call = self._inner.call_tool(
                prompt, tools=tools, tool_choice=tool_choice, system=system,
                temperature=temperature, max_tokens=max_tokens, model=model,
            )
        except Exception as exc:
            self._log(request=request, response=None, model=model, status="error", error=repr(exc))
            raise
        self._log(
            request=request,
            response={"tool_call": {"name": call.name, "arguments": call.arguments}},
            model=model, status="ok", error=None,
        )
        return call
