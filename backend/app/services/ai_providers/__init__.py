"""AI provider adapters for autonomous AI-to-AI orchestration.

Provider adapters wrap external LLM APIs (OpenAI, Anthropic) behind a common
interface so the orchestration service can switch between providers without
knowing provider-specific details. Provider API keys are never exposed to the
frontend; they are read from server-side environment variables only.
"""

from app.services.ai_providers.base import AIProvider, AIProviderError, ProviderCapability, ProviderConfig, ProviderResult
from app.services.ai_providers.provider_registry import ProviderRegistry, get_registry

__all__ = [
    "AIProvider",
    "AIProviderError",
    "ProviderCapability",
    "ProviderConfig",
    "ProviderResult",
    "ProviderRegistry",
    "get_registry",
]
