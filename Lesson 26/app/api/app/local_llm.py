"""Клиент к локальному LM Studio через OpenAI-совместимый HTTP API."""

from __future__ import annotations

import time
from typing import Any

import httpx

from .settings import Settings


class LocalLLMError(RuntimeError):
    def __init__(self, message: str, *, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


class LocalLLM:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.timeout_s, connect=10.0),
                base_url=self.settings.base_url,
                headers={"Authorization": f"Bearer {self.settings.api_key}"},
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def models(self) -> list[dict[str, Any]]:
        try:
            response = await self._get_client().get("/models")
        except httpx.HTTPError as exc:
            raise LocalLLMError(
                f"LM Studio недоступен по {self.settings.base_url}: {exc}",
                status=503,
            ) from exc
        if response.status_code >= 400:
            raise LocalLLMError(
                f"LM Studio /models вернул {response.status_code}: {response.text[:300]}",
                status=503,
            )
        payload = response.json()
        return payload.get("data") or []

    def selected_model(self, models: list[dict[str, Any]]) -> str:
        if self.settings.model:
            return self.settings.model
        for item in models:
            model_id = str(item.get("id") or "")
            if model_id and "embed" not in model_id.lower():
                return model_id
        return str(models[0].get("id") or "") if models else ""

    async def status(self) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            models = await self.models()
        except LocalLLMError as exc:
            return {
                "configured": True,
                "reachable": False,
                "models": [],
                "selected_model": self.settings.model or None,
                "elapsed_ms": round((time.perf_counter() - started) * 1000),
                "error": str(exc),
                **self.settings.public(),
            }
        return {
            "configured": True,
            "reachable": True,
            "models": models,
            "selected_model": self.selected_model(models),
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "error": None,
            **self.settings.public(),
        }

    async def chat(
        self,
        prompt: str,
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        system: str | None = None,
    ) -> dict[str, Any]:
        models = await self.models()
        model = self.selected_model(models)
        if not model:
            raise LocalLLMError("В LM Studio нет загруженных моделей.", status=503)
        root = self.settings.base_url.rsplit("/v1", 1)[0]
        body: dict[str, Any] = {
            "model": model,
            "input": prompt,
            "max_output_tokens": max_tokens or self.settings.max_tokens,
            "temperature": (
                self.settings.temperature if temperature is None else temperature
            ),
            "reasoning": "off",
            "stream": False,
        }
        if system:
            body["system_prompt"] = system
        started = time.perf_counter()
        try:
            response = await self._get_client().post(
                f"{root}/api/v1/chat", json=body
            )
        except httpx.ReadTimeout as exc:
            raise LocalLLMError(
                f"LM Studio не ответил за {self.settings.timeout_s:.0f} с", status=504
            ) from exc
        except httpx.HTTPError as exc:
            raise LocalLLMError(f"Ошибка LM Studio: {exc}") from exc
        elapsed_s = time.perf_counter() - started
        if response.status_code >= 400:
            raise LocalLLMError(
                f"LM Studio вернул {response.status_code}: {response.text[:500]}"
            )
        payload = response.json()
        output = payload.get("output") or []
        content = ""
        for item in output:
            if item.get("type") == "message" and item.get("content"):
                content += str(item["content"])
        stats = payload.get("stats") or {}
        completion_tokens = int(stats.get("total_output_tokens") or 0)
        prompt_tokens = int(stats.get("input_tokens") or 0)
        speed = stats.get("tokens_per_second")
        return {
            "model": model,
            "response": content,
            "finish_reason": "stop",
            "elapsed_s": round(elapsed_s, 3),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "reasoning_tokens": int(stats.get("reasoning_output_tokens") or 0),
            "total_tokens": prompt_tokens + completion_tokens,
            "tokens_per_second": (
                round(float(speed), 2)
                if speed is not None
                else (round(completion_tokens / elapsed_s, 2) if elapsed_s > 0 else 0.0)
            ),
            "prompt_chars": len(prompt),
            "response_chars": len(content),
            "request": {
                "max_tokens": body["max_output_tokens"],
                "temperature": body["temperature"],
                "reasoning": "off",
            },
        }
