"""Тесты урока 24 без внешней сети."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.citations import parse_json_object, quote_in_text
from app.llm import LLMAnswer
from app.main import app
from app.questions import CONTROL_QUESTIONS, QUESTIONS, TRAP_QUESTIONS, question_by_id
from app.rag import ask_question
from app.retrieval import VARIANT_BY_ID, IndexBundle, get_bundle


@pytest.fixture(scope="module")
def bundle() -> IndexBundle:
    return get_bundle(force=True)


def test_ten_controls_and_five_traps() -> None:
    assert len(QUESTIONS) == 15
    assert len(CONTROL_QUESTIONS) == 10
    assert len(TRAP_QUESTIONS) == 5
    assert all(item.kind == "control" for item in CONTROL_QUESTIONS)
    assert all(item.kind == "trap" for item in TRAP_QUESTIONS)
    assert all(item.source and item.terms for item in CONTROL_QUESTIONS)
    assert all(not item.source and not item.terms for item in TRAP_QUESTIONS)


def test_bundle_has_both_indexes(bundle: IndexBundle) -> None:
    status = bundle.status()
    assert status["corpus"]["documents"] == 3
    assert status["fixed"]["chunks"] > 100
    assert status["structure"]["chunks"] > 100
    assert status["structure"]["searchable_chunks"] > 100


def test_quote_is_verified_only_when_present_in_chunk() -> None:
    chunk = "MTTR (Mean Time To Recovery) | Среднее время восстановления."
    assert quote_in_text("MTTR (Mean Time To Recovery)", chunk) is True
    assert quote_in_text("среднее время восстановления", chunk) is True
    assert quote_in_text("MTTR — это магия", chunk) is False


def test_json_can_be_wrapped_in_markdown() -> None:
    parsed, error = parse_json_object('```json\n{"answer":"ok","sources":[]}\n```')
    assert error is None
    assert parsed == {"answer": "ok", "sources": []}


class FakeCitationLLM:
    def __init__(self, quote: str) -> None:
        self.quote = quote

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 1000,
        temperature: float = 0.1,
    ) -> LLMAnswer:
        payload = {
            "answer": "MTTR — среднее время восстановления; метрика DORA.",
            "sources": [{"source_id": "S1"}],
            "quotes": [{"source_id": "S1", "text": self.quote}],
        }
        return LLMAnswer(
            text=json.dumps(payload, ensure_ascii=False),
            elapsed_ms=1,
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        )


def test_structured_answer_contains_sources_and_verified_quote(bundle: IndexBundle) -> None:
    control = question_by_id(4)
    assert control is not None
    found = bundle.structure.search_variant(
        control.question,
        VARIANT_BY_ID["hybrid"],
        candidate_k=12,
        top_k=5,
        threshold=0.27,
    )
    chunk = found["results"][0]
    result = asyncio.run(
        ask_question(
            bundle,
            FakeCitationLLM(chunk["text"][:120]),
            control.question,
            top_k=5,
            threshold=0.27,
            control=control,
        )
    )
    assert result["sources"]
    assert result["quotes"]
    assert result["verification"]["quotes_verified"] >= 1
    assert result["verification"]["sources_present"] is True


def test_low_relevance_gate_refuses_without_llm(bundle: IndexBundle) -> None:
    control = question_by_id(4)
    assert control is not None
    result = asyncio.run(
        ask_question(
            bundle,
            FakeCitationLLM(""),
            control.question,
            top_k=5,
            threshold=1.0,
            control=control,
        )
    )
    assert result["gate_triggered"] is True
    assert result["verification"]["refused"] is True
    assert result["sources"] == []
    assert result["quotes"] == []


def test_api_health_and_search() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["lesson"] == 24
        assert health.json()["chunks"]["structure"] > 100
        search = client.post(
            "/api/search",
            json={
                "question": "Что означает MTTR в наборе метрик DORA?",
                "candidate_k": 12,
                "top_k": 5,
                "threshold": 0.27,
            },
        )
        assert search.status_code == 200
        assert search.json()["results"]
