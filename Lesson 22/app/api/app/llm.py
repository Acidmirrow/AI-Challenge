"""Минимальный OpenAI-совместимый клиент для RAG-ответов."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import openai
from openai import AsyncOpenAI

from .settings import Settings


class LLMError(RuntimeError):
    """Ошибка провайдера, которую можно показать в UI."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class LLMAnswer:
    text: str
    elapsed_ms: int
    usage: dict[str, int]


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: AsyncOpenAI | None = None

    def _get_client(self) -> AsyncOpenAI:
        if not self.settings.configured:
            raise LLMError(
                "LLM не настроен: добавьте ключ провайдера в config/secrets.properties "
                "и перезапустите API.",
                status=503,
            )
        if self._client is None:
            headers: dict[str, str] = {}
            if self.settings.provider == "opencode-go":
                headers = {
                    "x-opencode-session": self.settings.session_id,
                    "HTTP-Referer": "https://ai-challenge.local",
                    "X-Title": "AI Challenge Lesson 22",
                }
            self._client = AsyncOpenAI(
                api_key=self.settings.api_key,
                base_url=self.settings.base_url,
                timeout=self.settings.timeout_s,
                default_headers=headers,
            )
        return self._client

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 700,
        temperature: float = 0.1,
    ) -> LLMAnswer:
        started = time.perf_counter()
        try:
            response = await self._get_client().chat.completions.create(
                model=self.settings.model,
                messages=messages,  # type: ignore[arg-type]
                max_tokens=max_tokens,
                temperature=temperature,
            )
        except openai.APIStatusError as exc:
            status = getattr(exc, "status_code", 502)
            raise LLMError(_humanize(exc), status=502 if status < 500 else status) from exc
        except openai.APIConnectionError as exc:
            raise LLMError(f"Нет соединения с LLM: {exc}") from exc
        except openai.APIError as exc:
            raise LLMError(f"Ошибка LLM: {exc}") from exc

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


def _humanize(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    body = getattr(exc, "message", None) or str(exc)
    if status == 401:
        return "Провайдер отклонил ключ (401)."
    if status == 402:
        return "Провайдер вернул 402: закончился тариф или ключ не активен."
    if status == 429:
        return "Провайдер вернул 429: лимит запросов исчерпан."
    if status in (400, 404, 422):
        return f"Провайдер отклонил запрос: {body}"
    return f"Ошибка провайдера: {body}"


def as_public(answer: LLMAnswer) -> dict[str, Any]:
    return {
        "answer": answer.text,
        "elapsed_ms": answer.elapsed_ms,
        "usage": answer.usage,
    }
