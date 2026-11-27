"""Chat-completion client. OpenAI by default; Gemini via its OpenAI-compatible endpoint."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol

import openai

from app.core.exceptions import ServiceNotConfigured
from app.rag.embeddings import with_retries


class ChatModel(Protocol):
    model: str

    def complete(self, messages: list[dict[str, str]]) -> str: ...
    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]: ...


class OpenAIChatModel:
    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        temperature: float = 0.1,
        max_output_tokens: int = 800,
        max_retries: int = 4,
        timeout: float = 60.0,
        base_url: str | None = None,
    ) -> None:
        if not api_key:
            raise ServiceNotConfigured("An LLM API key (OPENAI_API_KEY / GEMINI_API_KEY) is not set")
        self.model = model
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.max_retries = max(1, max_retries)
        self._client = openai.OpenAI(api_key=api_key, base_url=base_url, timeout=timeout, max_retries=0)

    def complete(self, messages: list[dict[str, str]]) -> str:
        resp = with_retries(
            lambda: self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=self.max_output_tokens,
            ),
            attempts=self.max_retries,
            what="LLM request",
        )
        return (resp.choices[0].message.content or "").strip()

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        stream = with_retries(
            lambda: self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=self.max_output_tokens,
                stream=True,
            ),
            attempts=self.max_retries,
            what="LLM stream",
        )
        for event in stream:
            if event.choices and event.choices[0].delta and event.choices[0].delta.content:
                yield event.choices[0].delta.content
