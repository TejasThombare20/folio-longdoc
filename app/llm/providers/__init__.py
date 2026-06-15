"""Concrete LLM providers (Strategy implementations of ``LLMProvider``).

Each module self-registers with the provider registry on import, so adding a new
provider never requires editing the factory — only importing the module.
"""
