"""Локальный completer для урока 28: LM Studio native chat без reasoning."""

from __future__ import annotations

import time
from typing import Any

import httpx

from .llm import LLMAnswer, LLMError
from .settings import Settings


class LocalCompleter:
    """Адаптер LM Studio под общий интерфейс RAG-модели."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: httpx.AsyncClient | None = None

    def _client_or_create(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.local_timeout_s, connect=10.0),
                base_url=self.settings.local_base_url,
                headers={"Authorization": f"Bearer {self.settings.local_api_key}"},
            )
        return self._client

    def _root(self) -> str:
        return self.settings.local_base_url.rsplit("/v1", 1)[0]

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def status(self) -> dict[str, Any]:
        try:
            response = await self._client_or_create().get("/models")
        except httpx.HTTPError as exc:
            return {
                **self.settings.local_public(),
                "reachable": False,
                "error": f"LM Studio недоступен: {exc}",
                "models": [],
            }
        if response.status_code >= 400:
            return {
                **self.settings.local_public(),
                "reachable": False,
                "error": f"LM Studio /models вернул {response.status_code}",
                "models": [],
            }
        models = response.json().get("data") or []
        return {
            **self.settings.local_public(),
            "reachable": True,
            "error": None,
            "models": models,
            "loaded_models": [str(item.get("id")) for item in models],
        }

    def _messages_to_native(
        self, messages: list[dict[str, str]]
    ) -> tuple[str, str | None]:
        system_parts: list[str] = []
        user_parts: list[str] = []
        for message in messages:
            role = message.get("role")
            content = str(message.get("content") or "")
            if role == "system":
                system_parts.append(content)
            elif role == "assistant":
                user_parts.append(f"Ассистент: {content}")
            else:
                user_parts.append(content)
        system = "\n\n".join(system_parts) if system_parts else None
        return "\n\n".join(user_parts), system

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 900,
        temperature: float = 0.1,
    ) -> LLMAnswer:
        prompt, system = self._messages_to_native(messages)
        body: dict[str, Any] = {
            "model": self.settings.local_model,
            "input": prompt,
            "max_output_tokens": max_tokens,
            "temperature": temperature,
            "reasoning": "off",
            "stream": False,
        }
        if system:
            body["system_prompt"] = system
        started = time.perf_counter()
        try:
            response = await self._client_or_create().post(
                f"{self._root()}/api/v1/chat", json=body
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"Ошибка локальной модели: {exc}", status=503) from exc
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            raise LLMError(
                f"LM Studio вернул {response.status_code}: {response.text[:400]}",
                status=503,
            )
        payload = response.json()
        text = "".join(
            str(item.get("content") or "")
            for item in payload.get("output") or []
            if item.get("type") == "message"
        ).strip()
        stats = payload.get("stats") or {}
        prompt_tokens = int(stats.get("input_tokens") or 0)
        completion_tokens = int(stats.get("total_output_tokens") or 0)
        return LLMAnswer(
            text=text,
            elapsed_ms=elapsed_ms,
            usage={
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
                "tokens_per_second": int(float(stats.get("tokens_per_second") or 0)),
            },
        )
