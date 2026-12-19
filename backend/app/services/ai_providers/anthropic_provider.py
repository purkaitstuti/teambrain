"""Anthropic provider adapter.

Calls the Anthropic Messages API (``/v1/messages``). The API key is read from
the ``ANTHROPIC_API_KEY`` environment variable and never exposed to the
frontend.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.services.ai_providers.base import AIProvider, AIProviderError, ProviderCapability, ProviderConfig, ProviderResult


class AnthropicProvider(AIProvider):
    """Anthropic Messages API provider."""

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self._base_url = config.base_url or "https://api.anthropic.com/v1"

    @property
    def name(self) -> str:
        return "anthropic"

    @property
    def capabilities(self) -> set[str]:
        return {ProviderCapability.CHAT}

    async def invoke(
        self,
        messages: list[dict[str, str]],
        *,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> ProviderResult:
        """Invoke the Anthropic Messages API."""
        api_key = self._resolve_api_key()
        url = f"{self._base_url}/messages"

        # Anthropic requires max_tokens on every request.
        max_tokens = max_output_tokens or self.config.max_output_tokens or 1024

        # Separate system prompt from conversation messages; Anthropic takes
        # ``system`` as a top-level field and only user/assistant roles in
        # the ``messages`` array.
        anthropic_messages: list[dict[str, str]] = []
        for message in messages:
            role = message.get("role", "user")
            if role == "system":
                # Flatten any system messages into the top-level system prompt.
                if system_prompt is None:
                    system_prompt = message.get("content", "")
                continue
            content = message.get("content", "")
            anthropic_messages.append({"role": role, "content": content})

        payload: dict[str, Any] = {
            "model": self.config.model,
            "max_tokens": max_tokens,
            "messages": anthropic_messages,
        }
        if system_prompt:
            payload["system"] = system_prompt
        if temperature is not None:
            payload["temperature"] = temperature

        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        headers.update(self.config.extra_headers)

        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.config.request_timeout_seconds) as client:
                    response = await client.post(url, json=payload, headers=headers)
                if response.status_code == 401:
                    raise AIProviderError("Anthropic authentication failed: invalid API key")
                if response.status_code == 429:
                    raise AIProviderError(f"Anthropic rate limited (HTTP 429), attempt {attempt + 1}")
                if response.status_code >= 500:
                    raise AIProviderError(f"Anthropic server error (HTTP {response.status_code}), attempt {attempt + 1}")
                response.raise_for_status()
                data = response.json()
                break
            except httpx.HTTPStatusError as error:
                last_error = error
                if attempt == self.config.max_retries:
                    raise AIProviderError(f"Anthropic request failed after {attempt + 1} attempts: {error}")
                continue
            except httpx.RequestError as error:
                last_error = error
                if attempt == self.config.max_retries:
                    raise AIProviderError(f"Anthropic request failed after {attempt + 1} attempts: {error}")
                continue
        else:
            raise AIProviderError(f"Anthropic request failed: {last_error}")

        content_blocks = data.get("content", []) or []
        text_parts = [block.get("text", "") for block in content_blocks if block.get("type") == "text"]
        text = "".join(text_parts)
        usage = data.get("usage", {}) or {}

        return ProviderResult(
            provider=self.name,
            model=self.config.model,
            text=text,
            finish_reason=data.get("stop_reason"),
            usage={
                "prompt_tokens": usage.get("input_tokens", 0),
                "completion_tokens": usage.get("output_tokens", 0),
                "total_tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
            },
            raw=data,
        )
