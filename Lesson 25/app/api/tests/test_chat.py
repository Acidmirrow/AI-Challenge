"""Тесты урока 25 без реального провайдера."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.chat import ChatService
from app.llm import LLMAnswer
from app.main import app
from app.query import looks_incomplete, restore_query
from app.retrieval import IndexBundle, get_bundle
from app.store import ChatStore


@pytest.fixture(scope="module")
def bundle() -> IndexBundle:
    return get_bundle(force=True)


class FakeLLM:
    """Возвращает структурированный ответ с цитатой из первого фрагмента."""

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 900,
        temperature: float = 0.1,
    ) -> LLMAnswer:
        content = messages[-1]["content"]
        marker = content.find("chunk_id=")
        quote = ""
        if marker >= 0:
            line_end = content.find("\n", marker)
            body_start = line_end + 1
            quote = content[body_start : body_start + 160].strip()
        payload = {
            "answer": "Ответ по найденным фрагментам.",
            "sources": [{"source_id": "S1"}],
            "quotes": [{"source_id": "S1", "text": quote}] if quote else [],
        }
        return LLMAnswer(
            text=json.dumps(payload, ensure_ascii=False),
            elapsed_ms=1,
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        )


def test_restore_incomplete_question_uses_previous_turns() -> None:
    history = [
        {"role": "user", "content": "Что такое петля намерения?"},
        {
            "role": "assistant",
            "content": "Петля намерения переводит бизнес-замысел в спецификацию.",
            "sources": [{"section": "2.2 Петля намерения"}],
        },
    ]
    memory = {"goal": "Внедрить AI-Disrupt PDLC", "constraints": "только база"}
    assert looks_incomplete("А зачем она нужна?") is True
    restored = restore_query("А зачем она нужна?", history, memory)
    assert restored["incomplete"] is True
    assert "петля намерения" in restored["query"].lower()
    assert "2.2 Петля намерения" in restored["query"]


def test_complete_question_is_not_rewritten() -> None:
    restored = restore_query(
        "Какие метрики DORA показывают результат?",
        [],
        {"goal": "Цель"},
    )
    assert restored["incomplete"] is False
    assert restored["query"] == "Какие метрики DORA показывают результат?"


def test_store_keeps_goal_and_clarifications(tmp_path: Path) -> None:
    store = ChatStore(tmp_path / "chat.db")
    session = store.create_session(goal="Цель", constraints="Ограничение")
    store.add_message(session["id"], "user", "Вопрос")
    store.add_message(
        session["id"],
        "assistant",
        "Ответ",
        sources=[{"source": "doc.md", "section": "Раздел", "chunk_id": "c1"}],
    )
    updated = store.update_memory(session["id"], clarified="уточнение")
    assert updated is not None
    assert updated["goal"] == "Цель"
    assert updated["constraints"] == "Ограничение"
    assert updated["clarified"] == ["уточнение"]
    assert len(store.messages(session["id"])) == 2


def test_chat_turn_returns_sources_and_comparison(
    bundle: IndexBundle, tmp_path: Path
) -> None:
    store = ChatStore(tmp_path / "chat.db")
    service = ChatService(bundle, FakeLLM(), store)
    session = service.create_session(
        goal="Понять петлю намерения", constraints="Только база"
    )
    first = asyncio.run(service.chat_turn(session["id"], "Что такое петля намерения?"))
    assert first["sources"]
    assert first["restoration"]["incomplete"] is False
    second = asyncio.run(service.chat_turn(session["id"], "А зачем она нужна?"))
    assert second["restoration"]["incomplete"] is True
    assert "петля намерения" in second["restored_query"].lower()
    assert second["sources"]
    assert second["memory"]["goal"] == "Понять петлю намерения"
    assert len(store.messages(session["id"])) == 4


def test_scenario_runs_fifteen_user_turns(bundle: IndexBundle, tmp_path: Path) -> None:
    store = ChatStore(tmp_path / "chat.db")
    service = ChatService(bundle, FakeLLM(), store)
    result = asyncio.run(service.run_scenario("pilot"))
    assert result["user_messages"] == 15
    assert result["messages"] == 30
    assert result["checked"] == 5
    assert result["sources_present"] == 15
    assert result["goal_preserved"] is True
    assert result["constraints_preserved"] is True
    assert len(result["turns"]) == 15


def test_api_health_and_scenarios() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["lesson"] == 25
        assert health.json()["scenarios"] == 2
        scenarios = client.get("/api/scenarios")
        assert scenarios.status_code == 200
        assert len(scenarios.json()["scenarios"]) == 2
        assert all(item["messages"] == 15 for item in scenarios.json()["scenarios"])
