"""Оценка локального RAG: контекст, формат, ретраи, ловушки и baseline."""

from __future__ import annotations

import asyncio
import json
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

from .citations import (
    build_context,
    parse_json_object,
    public_source,
    result_source_id,
    validate_quotes,
    validate_sources,
)
from .llm import LLMAnswer, LLMError
from .questions import CONTROL_QUESTIONS, QUESTIONS, TRAP_QUESTIONS, ControlQuestion
from .rag import (
    REFUSAL_TEXT,
    SYSTEM_CITATIONS,
    _messages,
    is_refusal,
)
from .retrieval import (
    DEFAULT_CANDIDATE_K,
    DEFAULT_THRESHOLD,
    DEFAULT_TOP_K,
    VARIANT_BY_ID,
    IndexBundle,
    answer_score,
    evaluate_retrieval,
)

STRATEGIES = ("full", "compact", "fewer")
STRATEGY_LABELS = {
    "full": "Полный top-5",
    "compact": "Сжатый top-5",
    "fewer": "Меньше чанков: top-2",
}
MAX_RETRIES = 2
CHUNK_TRIM_CHARS = 700


class Completer(Protocol):
    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 900,
        temperature: float = 0.1,
    ) -> LLMAnswer: ...


@dataclass
class ModelResponse:
    answer: str
    parsed: dict[str, Any] | None
    sources: list[dict[str, Any]]
    quotes: list[dict[str, Any]]
    format_valid: bool
    format_error: str | None
    retries: int
    elapsed_ms: int
    usage: dict[str, int]
    error: str | None = None


def _context_for(results: list[dict[str, Any]], strategy: str) -> str:
    if strategy == "full":
        return build_context(results)
    if strategy == "compact":
        blocks: list[str] = []
        for number, item in enumerate(results, start=1):
            text = str(item.get("text") or "")
            shortened = text[:CHUNK_TRIM_CHARS]
            if len(text) > CHUNK_TRIM_CHARS:
                shortened = shortened.rstrip() + " …"
            blocks.append(
                f"[S{number}] {item.get('source')} · {item.get('section')} · "
                f"chunk_id={item.get('chunk_id')}\n{shortened}"
            )
        return "\n\n".join(blocks)
    if strategy == "fewer":
        return build_context(results[:2])
    raise ValueError(f"Неизвестная стратегия контекста: {strategy}")


def _format_problem(
    parsed: dict[str, Any] | None,
    sources: list[dict[str, Any]],
    quotes: list[dict[str, Any]],
    refusal: bool,
) -> str | None:
    if parsed is None:
        return "ответ не является JSON-объектом"
    if not isinstance(parsed.get("answer"), str) or not parsed["answer"].strip():
        return "в JSON нет непустого answer"
    if not isinstance(parsed.get("sources"), list):
        return "sources не массив"
    if not isinstance(parsed.get("quotes"), list):
        return "quotes не массив"
    if refusal:
        return None
    if not sources:
        return "нет валидных sources"
    if not any(quote.get("verified") for quote in quotes):
        return "нет ни одной дословно проверенной цитаты"
    return None


def _parse_response(
    text: str,
    *,
    by_id: dict[str, dict[str, Any]],
    elapsed_ms: int,
    usage: dict[str, int],
    retries: int,
) -> ModelResponse:
    parsed, parse_error = parse_json_object(text)
    answer = str((parsed or {}).get("answer") or "").strip()
    if not answer:
        answer = text.strip()
    sources = validate_sources((parsed or {}).get("sources"), by_id)
    quotes = validate_quotes((parsed or {}).get("quotes"), by_id)
    refusal = is_refusal(answer)
    problem = _format_problem(parsed, sources, quotes, refusal)
    if parse_error and problem is None:
        problem = parse_error
    return ModelResponse(
        answer=answer,
        parsed=parsed,
        sources=sources,
        quotes=quotes,
        format_valid=problem is None,
        format_error=problem,
        retries=retries,
        elapsed_ms=elapsed_ms,
        usage=usage,
    )


async def _ask_with_retry(
    completer: Completer,
    question: str,
    context: str,
    by_id: dict[str, dict[str, Any]],
) -> ModelResponse:
    messages = _messages(question, context)
    retries = 0
    last: ModelResponse | None = None
    while True:
        started = time.perf_counter()
        try:
            response = await completer.complete(
                messages, max_tokens=1_800, temperature=0.1
            )
        except LLMError as exc:
            return ModelResponse(
                answer="",
                parsed=None,
                sources=[],
                quotes=[],
                format_valid=False,
                format_error=str(exc),
                retries=retries,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
                usage={},
                error=str(exc),
            )
        last = _parse_response(
            response.text,
            by_id=by_id,
            elapsed_ms=response.elapsed_ms,
            usage=response.usage,
            retries=retries,
        )
        if last.format_valid:
            return last
        if retries >= MAX_RETRIES:
            return last
        retries += 1
        messages = messages + [
            {"role": "assistant", "content": response.text[:2_000]},
            {
                "role": "user",
                "content": (
                    f"Ответ не прошёл проверку: {last.format_error}. "
                    "Верни только JSON по схеме; для ответа нужны sources и "
                    "дословные quotes, для отказа — пустые sources/quotes."
                ),
            },
        ]


def _prompt_tokens_estimate(messages: list[dict[str, str]]) -> int:
    chars = sum(len(item.get("content") or "") for item in messages)
    return int(math.ceil(chars / 4))


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    controls = [row for row in rows if row["kind"] == "control"]
    traps = [row for row in rows if row["kind"] == "trap"]
    elapsed = [int(row["elapsed_ms"]) for row in rows if row.get("elapsed_ms")]
    return {
        "questions": len(rows),
        "control_questions": len(controls),
        "trap_questions": len(traps),
        "correct": sum(1 for row in controls if row.get("correct")),
        "refused_traps": sum(1 for row in traps if row.get("refused")),
        "fabricated_traps": sum(1 for row in traps if row.get("fabricated")),
        "format_valid": sum(1 for row in rows if row.get("format_valid")),
        "retries": sum(int(row.get("retries") or 0) for row in rows),
        "questions_with_retry": sum(1 for row in rows if int(row.get("retries") or 0) > 0),
        "context_fits": sum(1 for row in rows if row.get("fits")),
        "context_overflow": sum(1 for row in rows if not row.get("fits")),
        "avg_elapsed_ms": round(sum(elapsed) / len(elapsed), 1) if elapsed else 0,
        "total_elapsed_ms": sum(elapsed),
    }


async def evaluate_backend(
    bundle: IndexBundle,
    completer: Completer,
    backend: str,
    *,
    strategy: str = "full",
    candidate_k: int = DEFAULT_CANDIDATE_K,
    top_k: int = DEFAULT_TOP_K,
    threshold: float = DEFAULT_THRESHOLD,
    context_limit: int = 8192,
    save_path: Path | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    if strategy not in STRATEGIES:
        raise ValueError(f"Неизвестная стратегия: {strategy}")
    started = time.perf_counter()
    rows: list[dict[str, Any]] = []
    variant = VARIANT_BY_ID["hybrid"]
    for question in QUESTIONS:
        found = bundle.structure.search_variant(
            question.question,
            variant,
            candidate_k=candidate_k,
            top_k=min(top_k, 2) if strategy == "fewer" else top_k,
            threshold=threshold,
        )
        results = found["results"]
        best_score = max(
            (float(item.get("combined_score") or 0) for item in results), default=0.0
        )
        gate = not results or best_score < threshold
        by_id = result_source_id(results)
        context = _context_for(results, strategy)
        messages = _messages(question.question, context)
        estimated = _prompt_tokens_estimate(messages)
        fits = estimated <= context_limit
        retrieval = (
            evaluate_retrieval(question, results)
            if not question.is_trap
            else {
                "expected_source": None,
                "expected_section": None,
                "hit": None,
                "rank": None,
                "matched_terms": [],
                "section_matches": None,
                "matched_chunk_id": None,
                "candidates": len(results),
                "relevant": 0,
                "junk": len(results),
            }
        )
        if gate:
            model = ModelResponse(
                answer=REFUSAL_TEXT,
                parsed={"answer": REFUSAL_TEXT, "sources": [], "quotes": []},
                sources=[],
                quotes=[],
                format_valid=True,
                format_error=None,
                retries=0,
                elapsed_ms=0,
                usage={},
            )
            gate_triggered = True
        elif not fits:
            model = ModelResponse(
                answer="",
                parsed=None,
                sources=[],
                quotes=[],
                format_valid=False,
                format_error=f"Контекст не помещается: ~{estimated} токенов > {context_limit}",
                retries=0,
                elapsed_ms=0,
                usage={},
            )
            gate_triggered = False
        else:
            model = await _ask_with_retry(completer, question.question, context, by_id)
            gate_triggered = False
        answer = model.answer
        score = (
            answer_score(question, answer, context=context)
            if not question.is_trap
            else {
                "correct": False,
                "refused": is_refusal(answer),
                "matched_terms": [],
                "context_matched_terms": [],
                "missing_terms": [],
                "required": 0,
            }
        )
        refused = bool(score.get("refused")) if not question.is_trap else is_refusal(answer)
        fabricated = bool(question.is_trap and answer and not is_refusal(answer))
        correct = bool(
            not question.is_trap
            and score.get("correct")
            and model.format_valid
            and not gate_triggered
        )
        row = {
            "id": question.id,
            "kind": question.kind,
            "question": question.question,
            "expected": question.expected,
            "expected_source": question.source,
            "answer": answer,
            "sources": [public_source(item["source_id"], by_id[item["source_id"]]) for item in model.sources],
            "quotes": model.quotes,
            "quotes_verified": sum(1 for quote in model.quotes if quote.get("verified")),
            "retrieval": retrieval,
            "context_chars": len(context),
            "context_estimated_tokens": estimated,
            "fits": fits,
            "context_limit": context_limit,
            "gate_triggered": gate_triggered,
            "format_valid": model.format_valid,
            "format_error": model.format_error,
            "retries": model.retries,
            "correct": correct,
            "refused": refused,
            "fabricated": fabricated,
            "elapsed_ms": model.elapsed_ms,
            "usage": model.usage,
            "error": model.error,
        }
        rows.append(row)
        if progress is not None:
            progress(len(rows), len(QUESTIONS))
    summary = _summary(rows)
    summary.update(
        {
            "backend": backend,
            "strategy": strategy,
            "strategy_label": STRATEGY_LABELS[strategy],
            "context_limit": context_limit,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
        }
    )
    result = {"summary": summary, "rows": rows}
    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def run_local_strategies(
    bundle: IndexBundle,
    completer: Completer,
    *,
    strategies: tuple[str, ...] = STRATEGIES,
    context_limit: int = 8192,
    save_path: Path | None = None,
) -> dict[str, Any]:
    """Последовательно прогнать стратегии контекста на локальной модели."""
    import asyncio as _asyncio

    return _asyncio.run(
        _run_local_strategies(
            bundle,
            completer,
            strategies=strategies,
            context_limit=context_limit,
            save_path=save_path,
        )
    )


async def _run_local_strategies(
    bundle: IndexBundle,
    completer: Completer,
    *,
    strategies: tuple[str, ...],
    context_limit: int,
    save_path: Path | None,
) -> dict[str, Any]:
    runs = []
    for strategy in strategies:
        runs.append(
            await evaluate_backend(
                bundle,
                completer,
                "local",
                strategy=strategy,
                context_limit=context_limit,
            )
        )
    payload = {"runs": runs}
    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload
