"""Agents package — the BaseAgent template method.

The individual agents (Local Agent, Entity Resolver, Vocabulary, Judge, …) live in
their domain packages (``app/ingestion``, ``app/entity_graph``, ``app/contradiction``,
``app/query``) and predate this base. They receive a logging LLM provider from the
pipeline context (``ctx.agent_llm(name)``), so every call they make is recorded to
``llm_calls`` WITHOUT each agent re-implementing logging. ``BaseAgent`` captures that
same template (build_prompt → call → parse → log) for any new agent.
"""

from app.agents.base_agent import BaseAgent

__all__ = ["BaseAgent"]
