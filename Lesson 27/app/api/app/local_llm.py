"""Клиент LM Studio для урока 27: native chat, streaming, load/unload."""

from __future__ import annotations

import json
import time
from typing import Any, AsyncIterator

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

    def _root(self) -> str:
        return self.settings.base_url.rsplit("/v1", 1)[0]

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
        return response.json().get("data") or []

    def selected_model(self, models: list[dict[str, Any]]) -> str:
        if self.settings.model:
            return self.settings.model
        for item in models:
            model_id = str(item.get("id") or "")
            if model_id and "embed" not in model_id.lower():
                return model_id
        return str(models[0].get("id") or "") if models else ""

    async def status(self) -> dict[str, Any]:
        try:
            models = await self.models()
        except LocalLLMError as exc:
            return {
                "configured": True,
                "reachable": False,
                "models": [],
                "selected_model": self.settings.model or None,
                "error": str(exc),
                **self.settings.public(),
            }
        selected = self.selected_model(models)
        return {
            "configured": True,
            "reachable": True,
            "models": models,
            "selected_model": selected,
            "loaded_models": [m.get("id") for m in models],
            "error": None,
            **self.settings.public(),
        }

    async def load(self, *, context_length: int | None = None) -> dict[str, Any]:
        model = self.settings.model or await self._auto_model()
        started = time.perf_counter()
        try:
            response = await self._get_client().post(
                f"{self._root()}/api/v1/models/load",
                json={
                    "model": model,
                    "context_length": context_length or self.settings.context_length,
                },
                timeout=httpx.Timeout(180.0, connect=10.0),
            )
        except httpx.HTTPError as exc:
            raise LocalLLMError(f" Не удалось загрузить модель: {exc}", status=503) from exc
        elapsed = round(time.perf_counter() - started, 2)
        if response.status_code >= 400:
            raise LocalLLMError(
                f"LM Studio не загрузил модель {model}: {response.text[:500]}",
                status=503,
            )
        payload = response.json()
        return {
            "ok": True,
            "model": model,
            "elapsed_s": elapsed,
            "response": payload,
        }

    async def unload(self) -> dict[str, Any]:
        model = self.settings.model or await self._auto_model()
        try:
            response = await self._get_client().post(
                f"{self._root()}/api/v1/models/unload",
                json={"instance_id": model},
                timeout=60.0,
            )
        except httpx.HTTPError as exc:
            raise LocalLLMError(f"Не удалось выгрузить модель: {exc}", status=503) from exc
        if response.status_code >= 400:
            raise LocalLLMError(
                f"LM Studio не выгрузил модель: {response.text[:300]}", status=503
            )
        return {"ok": True, "model": model, "response": response.json()}

    async def _auto_model(self) -> str:
        return self.selected_model(await self.models())

    def _body(
        self,
        prompt: str,
        *,
        max_tokens: int | None,
        temperature: float | None,
        system: str | None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.settings.model or "",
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
        return body

    async def chat(
        self,
        prompt: str,
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        system: str | None = None,
    ) -> dict[str, Any]:
        model = await self._auto_model()
        body = self._body(
            prompt, max_tokens=max_tokens, temperature=temperature, system=system
        )
        body["model"] = model
        started = time.perf_counter()
        try:
            response = await self._get_client().post(
                f"{self._root()}/api/v1/chat", json=body
            )
        except httpx.HTTPError as exc:
            raise LocalLLMError(f"Ошибка LM Studio: {exc}") from exc
        elapsed = time.perf_counter() - started
        if response.status_code >= 400:
            raise LocalLLMError(
                f"LM Studio вернул {response.status_code}: {response.text[:400]}"
            )
        payload = response.json()
        content = "".join(
            str(item.get("content") or "")
            for item in payload.get("output") or []
            if item.get("type") == "message"
        )
        stats = payload.get("stats") or {}
        completion = int(stats.get("total_output_tokens") or 0)
        return {
            "model": model,
            "response": content,
            "elapsed_s": round(elapsed, 3),
            "prompt_tokens": int(stats.get("input_tokens") or 0),
            "completion_tokens": completion,
            "reasoning_tokens": int(stats.get("reasoning_output_tokens") or 0),
            "tokens_per_second": round(
                float(stats.get("tokens_per_second") or 0), 2
            ),
            "request": body,
        }

    async def stream_chat(
        self,
        prompt: str,
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        system: str | None = None,
        failure_after_chunks: int = 0,
    ) -> AsyncIterator[dict[str, Any]]:
        """Отдавать нормализованные SSE-события LM Studio по одному."""
        model = await self._auto_model()
        body = self._body(
            prompt, max_tokens=max_tokens, temperature=temperature, system=system
        )
        body["model"] = model
        body["stream"] = True
        chunks = 0
        try:
            async with self._get_client().stream(
                "POST", f"{self._root()}/api/v1/chat", json=body
            ) as response:
                if response.status_code >= 400:
                    text = (await response.aread()).decode()[:500]
                    raise LocalLLMError(
                        f"LM Studio вернул {response.status_code}: {text}"
                    )
                event_name = ""
                async for raw in response.aiter_lines():
                    line = raw.strip()
                    if not line:
                        continue
                    if line.startswith("event:"):
                        event_name = line[6:].strip()
                        continue
                    if not line.startswith("data:"):
                        continue
                    raw_data = line[5:].strip()
                    try:
                        data = json.loads(raw_data)
                    except ValueError:
                        yield {"event": "error", "data": {"message": raw_data}}
                        continue
                    if event_name == "message.delta":
                        chunks += 1
                        if failure_after_chunks and chunks >= failure_after_chunks:
                            raise LocalLLMError(
                                "Тестовый обрыв генерации: соединение с моделью потеряно"
                            )
                    yield {"event": event_name or data.get("type", "event"), "data": data}
        except httpx.HTTPError as exc:
            raise LocalLLMError(f"Соединение с LM Studio оборвалось: {exc}") from exc
