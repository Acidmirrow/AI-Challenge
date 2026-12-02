"""Тесты урока 23 без внешней сети."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.llm import LLMAnswer
from app.main import app
from app.questions import QUESTIONS, question_by_id
from app.rag import ask_question, evaluate_all
from app.query_rewrite import rewrite_query
from app.retrieval import IndexBundle, answer_score, evaluate_retrieval, get_bundle


@pytest.fixture(scope="module")
def bundle() -> IndexBundle:
    return get_bundle(force=True)


def test_ten_questions_include_exact_identifiers() -> None:
    assert len(QUESTIONS) == 10
    terms = {term for item in QUESTIONS for term in item.terms}
    assert "mttr" in terms
    assert "гост 19.102-77" in terms
    assert "2.0" in terms
    assert "r0" in terms
    assert all(item.question and item.expected and item.source for item in QUESTIONS)


def test_both_day21_indexes_are_built(bundle: IndexBundle) -> None:
    status = bundle.status()
    assert status["fixed"]["chunks"] > 100
    assert status["structure"]["chunks"] > 100
    assert status["fixed"]["searchable_chunks"] > 100
    assert status["structure"]["searchable_chunks"] > 100
    assert status["corpus"]["documents"] == 3


def test_lexical_hybrid_finds_exact_mttr_where_vector_misses(bundle: IndexBundle) -> None:
    control = question_by_id(4)
    assert control is not None
    vector = bundle.search_variant(
        control.question, "vector", candidate_k=12, top_k=5, threshold=0.27
    )
    hybrid = bundle.search_variant(
        control.question, "hybrid", candidate_k=12, top_k=5, threshold=0.27
    )
    vector_hit = evaluate_retrieval(control, vector["results"])
    hybrid_hit = evaluate_retrieval(control, hybrid["results"])
    assert vector_hit["hit"] is False
    assert hybrid_hit["hit"] is True


def test_refusal_is_not_scored_as_correct() -> None:
    control = question_by_id(5)
    assert control is not None
    score = answer_score(
        control,
        "В предоставленных фрагментах **описания уровней R0, R1, R2, R5 отсутствуют**. "
        "Есть только отдельные упоминания R0–R5.",
    )
    assert score["refused"] is True
    assert score["correct"] is False


def test_filter_limits_context_and_reports_junk(bundle: IndexBundle) -> None:
    control = question_by_id(5)
    assert control is not None
    result = bundle.search_variant(
        control.question, "vector_filter", candidate_k=12, top_k=5, threshold=0.27
    )
    assert len(result["results"]) <= 5
    assert result["candidates_after"] <= result["candidates_before"]
    assert evaluate_retrieval(control, result["results"])["junk"] >= 0


class FakeLLM:
    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 700,
        temperature: float = 0.1,
    ) -> LLMAnswer:
        return LLMAnswer(
            text="MTTR, DORA, версия 2.0, ГОСТ 19.102-77, R0 — R5. "
            "Это тестовый ответ по фрагментам.",
            elapsed_ms=1,
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        )


class ShortRewriteLLM(FakeLLM):
    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 700,
        temperature: float = 0.1,
    ) -> LLMAnswer:
        return LLMAnswer(
            text="AI-Dis",
            elapsed_ms=1,
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        )


def test_rewrite_falls_back_when_model_truncates_query() -> None:
    result = asyncio.run(
        rewrite_query(
            ShortRewriteLLM(),
            "Назови четыре контура AI-Disrupt PDLC: намерение, реализация, валидация и управление.",
        )
    )
    assert result["rewritten"] == result["original"]
    assert result["changed"] is False
    assert result["fallback_reason"]


def test_ask_and_evaluate_build_all_variants(bundle: IndexBundle) -> None:
    control = question_by_id(4)
    assert control is not None
    result = asyncio.run(
        ask_question(
            bundle,
            FakeLLM(),
            control.question,
            variant_id="rewrite",
            candidate_k=12,
            top_k=5,
            threshold=0.27,
            control=control,
        )
    )
    assert result["variant"] == "rewrite"
    assert result["rewrite"]["rewritten"]
    assert result["results"]
    assert result["answer"]["answer"]

    evaluated = asyncio.run(
        evaluate_all(
            bundle,
            FakeLLM(),
            candidate_k=12,
            top_k=5,
            threshold=0.27,
            concurrency=4,
        )
    )
    assert evaluated["total"] == 10
    assert len(evaluated["variants"]) == 5
    assert len(evaluated["questions"]) == 10
    assert all(item["variants"] for item in evaluated["questions"])
    assert evaluated["chunking"]["winner"] in {"fixed", "structure"}


def test_empty_query_returns_no_vector_chunks() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/search",
            json={
                "question": "???",
                "variant": "vector",
                "candidate_k": 12,
                "top_k": 5,
                "threshold": 0.27,
            },
        )
        assert response.status_code == 200
        assert response.json()["results"] == []


def test_api_health_and_search() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        payload = health.json()
        assert payload["lesson"] == 23
        assert payload["chunks"]["fixed"] > 100
        search = client.post(
            "/api/search",
            json={
                "question": "Что означает MTTR в наборе метрик DORA?",
                "variant": "hybrid",
                "candidate_k": 12,
                "top_k": 5,
                "threshold": 0.27,
            },
        )
        assert search.status_code == 200
        assert search.json()["results"]
        invalid = client.post(
            "/api/search",
            json={
                "question": "MTTR",
                "variant": "hybrid",
                "candidate_k": 3,
                "top_k": 10,
                "threshold": 0.27,
            },
        )
        assert invalid.status_code == 422
        rewrite_search = client.post(
            "/api/search",
            json={
                "question": "MTTR",
                "variant": "rewrite",
                "candidate_k": 12,
                "top_k": 5,
                "threshold": 0.27,
            },
        )
        assert rewrite_search.status_code == 400
