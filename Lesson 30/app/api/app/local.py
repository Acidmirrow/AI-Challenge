"""Локальный клиент урока 30: Qwen через native API LM Studio."""

from __future__ import annotations

import time
from typing import Any

import httpx

from .cloud import LLMAnswer, LLMError
from .settings import Settings


class LocalClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: httpx.AsyncClient | None = None

    def _client_or_create(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.local_timeout_s, connect=5.0),
                base_url=self.settings.local_base_url,
                headers={"Authorization": f"Bearer {self.settings.local_api_key}"},
            )
        return self._client

    def _root(self) -> str:
        return self.settings.local_base_url.rsplit("/v1", 1)[0]

    async def status(self) -> dict[str, Any]:
        try:
            response = await self._client_or_create().get("/models")
            response.raise_for_status()
            return {
                "reachable": True,
                "model": self.settings.local_model,
                "models": [str(item.get("id")) for item in response.json().get("data") or []],
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "reachable": False,
                "model": self.settings.local_model,
                "models": [],
                "error": str(exc),
            }

    async def complete(self, messages: list[dict[str, str]], *, max_tokens: int = 700) -> LLMAnswer:
        system = "\n\n".join(
            str(item.get("content") or "")
            for item in messages
            if item.get("role") == "system"
        )
        user = "\n\n".join(
            str(item.get("content") or "")
            for item in messages
            if item.get("role") != "system"
        )
        body = {
            "model": self.settings.local_model,
            "input": user,
            "max_output_tokens": max_tokens,
            "temperature": 0.1,
            "reasoning": "off",
            "stream": False,
        }
        if system:
            body["system_prompt"] = system
        started = time.perf_counter()
        try:
            response = await self._client_or_create().post(f"{self._root()}/api/v1/chat", json=body)
        except httpx.HTTPError as exc:
            raise LLMError(f"Локальная модель недоступна: {exc}", status=503) from exc
        elapsed = int((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            raise LLMError(f"LM Studio: {response.text[:300]}", status=503)
        payload = response.json()
        text = "".join(
            str(item.get("content") or "")
            for item in payload.get("output") or []
            if item.get("type") == "message"
        ).strip()
        stats = payload.get("stats") or {}
        return LLMAnswer(
            text=text,
            elapsed_ms=elapsed,
            usage={
                "prompt_tokens": int(stats.get("input_tokens") or 0),
                "completion_tokens": int(stats.get("total_output_tokens") or 0),
                "total_tokens": int(stats.get("input_tokens") or 0)
                + int(stats.get("total_output_tokens") or 0),
            },
        )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
