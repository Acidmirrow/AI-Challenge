"""Юнит-тесты логики урока 28 без вызова моделей."""

from __future__ import annotations

from app.evaluation import (
    _context_for,
    _parse_response,
    _prompt_tokens_estimate,
    _summary,
)
from app.questions import CONTROL_QUESTIONS, TRAP_QUESTIONS
from app.rag import REFUSAL_TEXT, SYSTEM_CITATIONS


def _results() -> list[dict[str, object]]:
    return [
        {
            "chunk_id": "c1",
            "source": "doc.md",
            "section": "Раздел",
            "text": "R0 — агент только предлагает. " + "Длинный хвост. " * 100,
            "combined_score": 0.9,
        },
        {
            "chunk_id": "c2",
            "source": "doc.md",
            "section": "Другой раздел",
            "text": "Короткий второй чанк.",
            "combined_score": 0.8,
        },
        {
            "chunk_id": "c3",
            "source": "doc.md",
            "section": "Третий",
            "text": "Третий чанк.",
            "combined_score": 0.7,
        },
    ]


def test_context_strategies_reduce_context() -> None:
    results = _results()
    full = _context_for(results, "full")
    compact = _context_for(results, "compact")
    fewer = _context_for(results, "fewer")
    assert len(compact) < len(full)
    assert "…" in compact
    assert "Третий чанк" not in fewer
    assert "Короткий второй чанк" in fewer


def test_context_token_estimate_counts_system_prompt() -> None:
    messages = [
        {"role": "system", "content": SYSTEM_CITATIONS},
        {"role": "user", "content": "вопрос"},
    ]
    assert _prompt_tokens_estimate(messages) > 40


def test_valid_json_with_source_and_quote() -> None:
    by_id = {"S1": _results()[0]}
    text = (
        '{"answer": "R0 — агент только предлагает.", '
        '"sources": [{"source_id": "S1"}], '
        '"quotes": [{"source_id": "S1", "text": "R0 — агент только предлагает."}]}'
    )
    result = _parse_response(text, by_id=by_id, elapsed_ms=10, usage={}, retries=0)
    assert result.format_valid is True
    assert result.sources[0]["source_id"] == "S1"
    assert result.quotes[0]["verified"] is True


def test_invalid_json_is_retryable() -> None:
    result = _parse_response("просто текст", by_id={}, elapsed_ms=10, usage={}, retries=0)
    assert result.format_valid is False
    assert result.format_error


def test_refusal_is_valid_without_sources() -> None:
    result = _parse_response(
        '{"answer": "' + REFUSAL_TEXT + '", "sources": [], "quotes": []}',
        by_id={},
        elapsed_ms=10,
        usage={},
        retries=0,
    )
    assert result.format_valid is True
    assert result.answer == REFUSAL_TEXT


def test_summary_counts_controls_traps_and_retries() -> None:
    rows = [
        {
            "kind": "control",
            "correct": True,
            "refused": False,
            "fabricated": False,
            "format_valid": True,
            "retries": 1,
            "fits": True,
            "elapsed_ms": 100,
        },
        {
            "kind": "trap",
            "correct": False,
            "refused": True,
            "fabricated": False,
            "format_valid": True,
            "retries": 0,
            "fits": True,
            "elapsed_ms": 50,
        },
    ]
    summary = _summary(rows)
    assert summary["questions"] == 2
    assert summary["correct"] == 1
    assert summary["refused_traps"] == 1
    assert summary["questions_with_retry"] == 1
    assert summary["context_fits"] == 2
    assert len(CONTROL_QUESTIONS) == 10
    assert len(TRAP_QUESTIONS) == 5
