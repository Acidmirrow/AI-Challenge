"""Тесты урока 26 без запуска локальной модели."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.benchmark import PROMPTS, read_measurements
from app.local_llm import LocalLLM
from app.main import app
from app.settings import Settings


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        base_url="http://local.test/v1",
        model="qwen/test",
        api_key="test",
        timeout_s=10,
        max_tokens=64,
        temperature=0.2,
        measurements_path=tmp_path / "measurements.json",
    )


def test_settings_public_does_not_expose_key(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    public = settings.public()
    assert "api_key" not in public
    assert public["base_url"] == "http://local.test/v1"


def test_measurements_missing_is_explicit(tmp_path: Path) -> None:
    result = read_measurements(tmp_path / "missing.json")
    assert result["available"] is False
    assert "message" in result


def test_measurements_file_is_read(tmp_path: Path) -> None:
    path = tmp_path / "measurements.json"
    path.write_text(json.dumps({"hardware": {"ram_gb": 24}}), encoding="utf-8")
    result = read_measurements(path)
    assert result["available"] is True
    assert result["hardware"]["ram_gb"] == 24


def test_prompt_set_has_three_difficulties() -> None:
    assert len(PROMPTS) == 3
    assert {item["difficulty"] for item in PROMPTS} == {"простой", "средний", "сложный"}


@pytest.mark.asyncio
async def test_chat_parses_usage_and_speed(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200, json={"data": [{"id": "qwen/test", "owned_by": "local"}]}
            )
        return httpx.Response(
            200,
            json={
                "output": [{"type": "message", "content": "Париж"}],
                "stats": {
                    "input_tokens": 7,
                    "total_output_tokens": 1,
                    "reasoning_output_tokens": 0,
                    "tokens_per_second": 20.0,
                },
            },
        )

    llm = LocalLLM(_settings(tmp_path))
    llm._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://local.test/v1"
    )
    try:
        result = await llm.chat("Столица Франции?", max_tokens=8)
    finally:
        await llm.close()
    assert result["response"] == "Париж"
    assert result["completion_tokens"] == 1
    assert result["tokens_per_second"] > 0


def test_api_health_works_without_local_server() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json()["lesson"] == 26
        assert "local" in response.json()
