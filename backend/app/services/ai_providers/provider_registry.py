"""Provider registry for AI provider adapters.

Holds configured provider instances keyed by provider name. Providers are
registered at startup from environment configuration so the orchestration
service can look them up by name without knowing how they were constructed.
"""

from __future__ import annotations

import os
from typing import Any

from app.services.ai_providers.anthropic_provider import AnthropicProvider
from app.services.ai_providers.base import AIProvider, ProviderConfig
from app.services.ai_providers.openai_provider import OpenAIProvider


class ProviderRegistry:
    """Registry of configured AI providers."""

    def __init__(self) -> None:
        self._providers: dict[str, AIProvider] = {}

    def register(self, name: str, provider: AIProvider) -> None:
        """Register a provider under ``name`` (overwrites any existing entry)."""
        self._providers[name] = provider

    def get(self, name: str) -> AIProvider:
        """Return the registered provider for ``name``, raising if missing."""
        provider = self._providers.get(name)
        if provider is None:
            raise KeyError(f"AI provider not configured: {name}")
        return provider

    def has(self, name: str) -> bool:
        """Return True if a provider is registered under ``name``."""
        return name in self._providers

    def names(self) -> list[str]:
        """Return all registered provider names."""
        return list(self._providers.keys())

    @classmethod
    def from_environment(cls) -> "ProviderRegistry":
        """Build a registry from environment variables.

        Reads ``OPENAI_API_KEY``/``OPENAI_MODEL`` and
        ``ANTHROPIC_API_KEY``/``ANTHROPIC_MODEL``. A provider is only
        registered when its API key is present, so orchestration gracefully
        degrades when no provider keys are configured.
        """
        registry = cls()

        openai_key = os.getenv("OPENAI_API_KEY", "").strip()
        if openai_key:
            registry.register(
                "openai",
                OpenAIProvider(
                    ProviderConfig(
                        provider="openai",
                        api_key=openai_key,
                        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                        base_url=os.getenv("OPENAI_BASE_URL") or None,
                        max_output_tokens=_parse_int(os.getenv("OPENAI_MAX_OUTPUT_TOKENS")),
                        request_timeout_seconds=_parse_int(os.getenv("AI_REQUEST_TIMEOUT_SECONDS")) or 120,
                        max_retries=_parse_int(os.getenv("AI_MAX_RETRIES")) or 2,
                    )
                ),
            )

        anthropic_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        if anthropic_key:
            registry.register(
                "anthropic",
                AnthropicProvider(
                    ProviderConfig(
                        provider="anthropic",
                        api_key=anthropic_key,
                        model=os.getenv("ANTHROPIC_MODEL", "claude-3-haiku-20240307"),
                        base_url=os.getenv("ANTHROPIC_BASE_URL") or None,
                        max_output_tokens=_parse_int(os.getenv("ANTHROPIC_MAX_OUTPUT_TOKENS")),
                        request_timeout_seconds=_parse_int(os.getenv("AI_REQUEST_TIMEOUT_SECONDS")) or 120,
                        max_retries=_parse_int(os.getenv("AI_MAX_RETRIES")) or 2,
                    )
                ),
            )

        return registry


def _parse_int(value: str | None) -> int | None:
    if value is None or value.strip() == "":
        return None
    try:
        return int(value)
    except ValueError:
        return None


# Global registry instance. Populated lazily via :func:`get_registry`.
_registry: ProviderRegistry | None = None


def get_registry() -> ProviderRegistry:
    """Return the global provider registry, building it from env on first use."""
    global _registry
    if _registry is None:
        _registry = ProviderRegistry.from_environment()
    return _registry
