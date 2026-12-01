"""Тесты RAG-пайплайна урока 22 без внешней сети."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.llm import LLMAnswer
from app.questions import QUESTIONS, question_by_id
from app.rag import ask_question, evaluate_all
from app.retrieval import RetrievalIndex, evaluate_retrieval, get_index


@pytest.fixture(scope="module")
def index() -> RetrievalIndex:
    return get_index(force=True)


def test_ten_control_questions_have_expectations() -> None:
    assert len(QUESTIONS) == 10
    assert all(item.question and item.expected and item.source for item in QUESTIONS)
    assert all(item.source.endswith(".md") for item in QUESTIONS)


def test_corpus_has_enough_pages(index: RetrievalIndex) -> None:
    corpus = index.status()["corpus"]
    assert corpus["documents"] >= 3
    assert corpus["chars"] >= 20_000
    assert len(index.chunks) > 100


def test_search_finds_expected_source_for_question(index: RetrievalIndex) -> None:
    control = question_by_id(3)
    assert control is not None
    results = index.search(control.question, 5)
    retrieval = evaluate_retrieval(control, results)
    assert retrieval["hit"] is True
    assert retrieval["rank"] is not None
    assert retrieval["matched_chunk_id"]


class FakeLLM:
    def __init__(self, rag_answer: str = "не знаю") -> None:
        self.rag_answer = rag_answer
        self.calls: list[list[dict[str, str]]] = []

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 700,
        temperature: float = 0.1,
    ) -> LLMAnswer:
        self.calls.append(messages)
        is_rag = "Фрагменты базы" in messages[-1]["content"]
        return LLMAnswer(
            text=self.rag_answer if is_rag else "Без базы: не знаю.",
            elapsed_ms=1,
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        )


def test_ask_both_returns_two_modes(index: RetrievalIndex) -> None:
    control = question_by_id(1)
    assert control is not None
    fake = FakeLLM("Петля намерения и петля реализации, валидация и управление.")
    result = asyncio.run(
        ask_question(index, fake, control.question, top_k=5, mode="both", control=control)
    )
    assert result["rag"]["answer"]
    assert result["no_rag"]["answer"]
    assert result["rag"]["correct"] is True
    assert result["no_rag"]["correct"] is False
    assert len(fake.calls) == 2


def test_evaluate_all_builds_error_groups(index: RetrievalIndex) -> None:
    fake = FakeLLM("намерение реализация валидация")
    result = asyncio.run(evaluate_all(index, fake, top_k=5, concurrency=2))
    assert result["total"] == 10
    assert len(result["questions"]) == 10
    summary = result["summary"]
    assert 0 <= summary["rag_correct"] <= 10
    assert 0 <= summary["no_rag_correct"] <= 10
    assert summary["retrieval_hits"] + summary["retrieval_misses"] == 10
    assert summary["generation_misses"] >= 0
    assert all(
        item["verdict"] in {"ok", "retrieval_miss", "generation_miss", "llm_error"}
        for item in result["questions"]
    )
