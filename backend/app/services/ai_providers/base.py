"""Base AI provider interface and shared data structures.

All provider adapters inherit from :class:`AIProvider` and implement the
``invoke`` method to call the underlying provider API. Configuration and
results are normalized so the orchestration layer is provider-agnostic.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class AIProviderError(Exception):
    """Raised when a provider operation fails (network, auth, rate limit, etc.)."""


class ProviderCapability:
    """Named capabilities a provider may advertise."""

    CHAT = "chat"
    EMBEDDING = "embedding"


@dataclass
class ProviderConfig:
    """Configuration for a provider instance.

    ``api_key`` must come from server-side environment variables and is never
    exposed to the frontend.
    """

    provider: str
    api_key: str
    model: str
    base_url: str | None = None
    max_output_tokens: int | None = None
    request_timeout_seconds: int = 120
    max_retries: int = 2
    extra_headers: dict[str, str] = field(default_factory=dict)


@dataclass
class ProviderResult:
    """Normalized result from a provider invocation."""

    provider: str
    model: str
    text: str
    finish_reason: str | None = None
    usage: dict[str, int] = field(default_factory=dict)
    raw: dict[str, Any] | None = None


class AIProvider(ABC):
    """Abstract base class for AI provider adapters."""

    def __init__(self, config: ProviderConfig):
        self.config = config

    @property
    @abstractmethod
    def name(self) -> str:
        """Short provider name (e.g. ``openai`` or ``anthropic``)."""

    @property
    @abstractmethod
    def capabilities(self) -> set[str]:
        """Set of :class:`ProviderCapability` values this provider supports."""

    @abstractmethod
    async def invoke(
        self,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> ProviderResult:
        """Send a chat completion to the provider and return a normalized result.

        Parameters
        ----------
        messages:
            Chat messages in ``{"role": "...", "content": "..."}`` form.
        system_prompt:
            Optional system/developer instruction prepended to the conversation.
        temperature:
            Sampling temperature, forwarded to the provider when supported.
        max_output_tokens:
            Override the configured max output tokens for this call.
        """

    def _resolve_api_key(self) -> str:
        """Return the configured API key (already resolved from env at construction)."""
        if not self.config.api_key:
            raise AIProviderError(f"API key not configured for provider {self.config.provider}")
        return self.config.api_key


def get_env(name: str, default: str | None = None) -> str | None:
    """Read an environment variable without logging its value."""
    return os.getenv(name, default)
