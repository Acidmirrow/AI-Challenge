"""Тесты урока 27 без реальной модели."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.local_llm import LocalLLM
from app.main import app
from app.manager import GenerationBusy, GenerationManager
from app.settings import Settings


def _settings() -> Settings:
    return Settings(
        base_url="http://local.test/v1",
        model="qwen/test",
        api_key="test",
        timeout_s=10,
        max_tokens=32,
        temperature=0.2,
        context_length=4096,
    )


class StreamTransport(httpx.AsyncBaseTransport):
    def __init__(self, lines: list[str]) -> None:
        self.lines = lines

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200, json={"data": [{"id": "qwen/test", "owned_by": "local"}]}
            )
        content = "".join(self.lines).encode()
        return httpx.Response(200, content=content)


def test_manager_allows_only_one_generation() -> None:
    manager = GenerationManager()
    first = manager.begin("s1")
    with pytest.raises(GenerationBusy):
        manager.begin("s1")
    assert manager.get("s1") is first
    manager.cancel("s1")
    assert first.cancelled is True
    manager.finish(first)
    second = manager.begin("s1")
    assert second.request_id != first.request_id


@pytest.mark.asyncio
async def test_stream_parser_yields_lmstudio_events() -> None:
    lines = [
        'event: chat.start\ndata: {"type":"chat.start"}\n\n',
        'event: message.delta\ndata: {"type":"message.delta","content":"Па"}\n\n',
        'event: message.delta\ndata: {"type":"message.delta","content":"риж"}\n\n',
        'event: chat.end\ndata: {"type":"chat.end","result":{"output":[{"type":"message","content":"Париж"}]}}\n\n',
    ]
    llm = LocalLLM(_settings())
    llm._client = httpx.AsyncClient(
        transport=StreamTransport(lines), base_url="http://local.test/v1"
    )
    try:
        events = [item async for item in llm.stream_chat("Столица?", max_tokens=32)]
    finally:
        await llm.close()
    assert [item["event"] for item in events] == [
        "chat.start",
        "message.delta",
        "message.delta",
        "chat.end",
    ]
    assert events[1]["data"]["content"] == "Па"


@pytest.mark.asyncio
async def test_stream_can_simulate_mid_generation_failure() -> None:
    lines = [
        'event: message.delta\ndata: {"type":"message.delta","content":"Па"}\n\n',
        'event: message.delta\ndata: {"type":"message.delta","content":"риж"}\n\n',
    ]
    llm = LocalLLM(_settings())
    llm._client = httpx.AsyncClient(
        transport=StreamTransport(lines), base_url="http://local.test/v1"
    )
    try:
        with pytest.raises(Exception, match="обрыв"):
            _ = [item async for item in llm.stream_chat("Столица?", failure_after_chunks=1)]
    finally:
        await llm.close()


def test_api_health_and_generation_state() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json()["lesson"] == 27
        assert "generation" in response.json()
        assert client.get("/api/generation").status_code == 200
