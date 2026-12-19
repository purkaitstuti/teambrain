"""OpenAI provider adapter.

Calls the OpenAI Chat Completions API (``/chat/completions``). The API key is
read from the ``OPENAI_API_KEY`` environment variable and never exposed to the
frontend.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.services.ai_providers.base import AIProvider, AIProviderError, ProviderCapability, ProviderConfig, ProviderResult


class OpenAIProvider(AIProvider):
    """OpenAI chat completion provider."""

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self._base_url = config.base_url or "https://api.openai.com/v1"

    @property
    def name(self) -> str:
        return "openai"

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
        """Invoke the OpenAI Chat Completions API."""
        api_key = self._resolve_api_key()
        url = f"{self._base_url}/chat/completions"

        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": self._build_messages(messages, system_prompt),
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if max_output_tokens is not None:
            payload["max_tokens"] = max_output_tokens
        elif self.config.max_output_tokens is not None:
            payload["max_tokens"] = self.config.max_output_tokens

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        headers.update(self.config.extra_headers)

        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.config.request_timeout_seconds) as client:
                    response = await client.post(url, json=payload, headers=headers)
                if response.status_code == 401:
                    raise AIProviderError("OpenAI authentication failed: invalid API key")
                if response.status_code == 429:
                    # Rate limited: retry after a short backoff handled by caller loop
                    raise AIProviderError(f"OpenAI rate limited (HTTP 429), attempt {attempt + 1}")
                if response.status_code >= 500:
                    raise AIProviderError(f"OpenAI server error (HTTP {response.status_code}), attempt {attempt + 1}")
                response.raise_for_status()
                data = response.json()
                break
            except httpx.HTTPStatusError as error:
                last_error = error
                if attempt == self.config.max_retries:
                    raise AIProviderError(f"OpenAI request failed after {attempt + 1} attempts: {error}")
                continue
            except httpx.RequestError as error:
                last_error = error
                if attempt == self.config.max_retries:
                    raise AIProviderError(f"OpenAI request failed after {attempt + 1} attempts: {error}")
                continue
        else:
            raise AIProviderError(f"OpenAI request failed: {last_error}")

        choice = data.get("choices", [{}])[0]
        message = choice.get("message", {})
        text = message.get("content", "") or ""
        usage = data.get("usage", {}) or {}

        return ProviderResult(
            provider=self.name,
            model=self.config.model,
            text=text,
            finish_reason=choice.get("finish_reason"),
            usage={
                "prompt_tokens": usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0),
                "total_tokens": usage.get("total_tokens", 0),
            },
            raw=data,
        )

    def _build_messages(
        self, messages: list[dict[str, str]], system_prompt: str | None = None
    ) -> list[dict[str, str]]:
        """Build the OpenAI messages array, prepending system prompt if given."""
        out: list[dict[str, str]] = []
        if system_prompt:
            out.append({"role": "system", "content": system_prompt})
        for message in messages:
            role = message.get("role", "user")
            content = message.get("content", "")
            out.append({"role": role, "content": content})
        return out
