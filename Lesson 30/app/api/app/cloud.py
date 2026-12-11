"""Облачный клиент урока 30. Ключ используется только на сервере."""

from __future__ import annotations

import time
from dataclasses import dataclass

import openai
from openai import AsyncOpenAI

from .settings import Settings


class LLMError(RuntimeError):
    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class LLMAnswer:
    text: str
    elapsed_ms: int
    usage: dict[str, int]


class CloudClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: AsyncOpenAI | None = None

    def _client_or_raise(self) -> AsyncOpenAI:
        if not self.settings.cloud_configured:
            raise LLMError("Облачный провайдер не настроен", status=503)
        if self._client is None:
            headers = {
                "x-opencode-session": "ai-challenge-lesson-30",
                "HTTP-Referer": "https://ai-challenge.local",
                "X-Title": "AI Challenge Lesson 30",
            }
            self._client = AsyncOpenAI(
                api_key=self.settings.api_key,
                base_url=self.settings.base_url,
                timeout=self.settings.timeout_s,
                default_headers=headers,
            )
        return self._client

    async def complete(
        self, messages: list[dict[str, str]], *, max_tokens: int = 800
    ) -> LLMAnswer:
        started = time.perf_counter()
        try:
            response = await self._client_or_raise().chat.completions.create(
                model=self.settings.model,
                messages=messages,  # type: ignore[arg-type]
                max_tokens=max_tokens,
                temperature=0.1,
            )
        except openai.APIConnectionError as exc:
            raise LLMError(f"Нет сети или облако недоступно: {exc}", status=503) from exc
        except openai.APIStatusError as exc:
            raise LLMError(f"Облачный провайдер: {exc}", status=502) from exc
        except openai.APIError as exc:
            raise LLMError(f"Облачная ошибка: {exc}", status=502) from exc
        text = (response.choices[0].message.content or "").strip()
        usage = {
            "prompt_tokens": int(getattr(response.usage, "prompt_tokens", 0) or 0),
            "completion_tokens": int(getattr(response.usage, "completion_tokens", 0) or 0),
            "total_tokens": int(getattr(response.usage, "total_tokens", 0) or 0),
        }
        return LLMAnswer(
            text=text,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
            usage=usage,
        )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
