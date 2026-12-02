"""RAG урока 23: вектор + BM25 + фильтр + rewrite и сравнение вариантов."""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from .llm import LLMAnswer, LLMError
from .query_rewrite import rewrite_query
from .questions import QUESTIONS, ControlQuestion
from .retrieval import (
    DEFAULT_CANDIDATE_K,
    DEFAULT_THRESHOLD,
    DEFAULT_TOP_K,
    VARIANTS,
    IndexBundle,
    answer_score,
    evaluate_retrieval,
)

SYSTEM_RAG = (
    "Ты — ассистент, который отвечает на вопросы только по предоставленным фрагментам "
    "документов. Не добавляй знания из памяти, если их нет в контексте. "
    "Если ответа во фрагментах нет, прямо скажи: «В предоставленных фрагментах ответа нет». "
    "Отвечай по-русски, кратко и по делу; указывай названия документов и разделов, "
    "если они помогают понять ответ."
)


class Completer(Protocol):
    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 700,
        temperature: float = 0.1,
    ) -> LLMAnswer: ...


def build_context(results: list[dict[str, Any]]) -> str:
    blocks = []
    for number, item in enumerate(results, start=1):
        blocks.append(
            f"[{number}] {item.get('source')} · {item.get('section') or item.get('title')}\n"
            f"{item.get('text') or ''}"
        )
    return "\n\n".join(blocks)


def _rag_messages(question: str, context: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_RAG},
        {
            "role": "user",
            "content": (
                "Фрагменты базы:\n\n"
                f"{context}\n\n"
                "Вопрос: "
                f"{question}\n\n"
                "Ответь только по этим фрагментам."
            ),
        },
    ]


async def _answer(
    llm: Completer,
    question: str,
    *,
    context: str,
    control: ControlQuestion | None = None,
) -> dict[str, Any]:
    try:
        result = await llm.complete(
            _rag_messages(question, context),
            max_tokens=700,
            temperature=0.1,
        )
    except LLMError as exc:
        return {"answer": "", "correct": False, "error": str(exc), "usage": {}}
    payload: dict[str, Any] = {
        "answer": result.text,
        "elapsed_ms": result.elapsed_ms,
        "usage": result.usage,
        "error": None,
    }
    if control is not None:
        payload.update(answer_score(control, result.text, context=context))
    return payload


async def ask_question(
    bundle: IndexBundle,
    llm: Completer,
    question: str,
    *,
    variant_id: str = "hybrid",
    candidate_k: int = DEFAULT_CANDIDATE_K,
    top_k: int = DEFAULT_TOP_K,
    threshold: float = DEFAULT_THRESHOLD,
    control: ControlQuestion | None = None,
) -> dict[str, Any]:
    variant = next((item for item in VARIANTS if item.id == variant_id), None)
    if variant is None:
        raise ValueError(f"Неизвестный вариант: {variant_id}")
    rewrite: dict[str, Any] | None = None
    search_query = question
    if variant.rewrite:
        rewrite = await rewrite_query(llm, question)
        search_query = str(rewrite.get("rewritten") or question)
    found = bundle.search_variant(
        search_query,
        variant_id,
        candidate_k=candidate_k,
        top_k=top_k,
        threshold=threshold,
    )
    retrieval = evaluate_retrieval(control, found["results"]) if control else {
        "expected_source": None,
        "expected_section": None,
        "hit": None,
        "rank": None,
        "matched_terms": [],
        "matched_chunk_id": None,
        "candidates": len(found["results"]),
        "relevant": 0,
        "junk": len(found["results"]),
    }
    context = build_context(found["results"])
    answer = await _answer(llm, question, context=context, control=control)
    return {
        "question": question,
        "id": control.id if control else None,
        "expected": control.expected if control else None,
        "expected_source": control.source if control else None,
        "expected_section": control.section if control else None,
        "variant": variant_id,
        "label": variant.label,
        "strategy": variant.strategy,
        "rewrite": rewrite,
        "search_query": search_query,
        "retrieval": retrieval,
        "candidate_k": candidate_k,
        "top_k": top_k,
        "threshold": threshold,
        "candidates_before": found["candidates_before"],
        "candidates_after": found["candidates_after"],
        "context_chars": len(context),
        "results": found["results"],
        "answer": answer,
    }


def _summary_for(
    variant_id: str,
    label: str,
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    hits = sum(1 for row in rows if (row.get("retrieval") or {}).get("hit"))
    junk_values: list[int] = []
    for row in rows:
        value = (row.get("retrieval") or {}).get("junk")
        if value is not None:
            junk_values.append(int(value))
    junk = sum(junk_values)
    answers = [row.get("answer") or {} for row in rows]
    correct = sum(1 for item in answers if item.get("correct"))
    tokens = sum(int((item.get("usage") or {}).get("total_tokens") or 0) for item in answers)
    elapsed = sum(int(item.get("elapsed_ms") or 0) for item in answers)
    return {
        "variant": variant_id,
        "label": label,
        "total": len(rows),
        "retrieval_hits": hits,
        "retrieval_misses": len(rows) - hits,
        "junk_chunks": junk,
        "junk_avg": round(junk / len(junk_values), 2) if junk_values else 0,
        "rag_correct": correct,
        "rag_accuracy": round(correct / len(rows), 3) if rows else 0,
        "context_chars_avg": round(
            sum(int(row.get("context_chars") or 0) for row in rows) / len(rows), 1
        ) if rows else 0,
        "tokens": tokens,
        "elapsed_ms": elapsed,
        "llm_errors": sum(1 for item in answers if item.get("error")),
    }


def _chunking_verdict(
    bundle: IndexBundle,
    summaries: list[dict[str, Any]],
) -> dict[str, Any]:
    by_variant = {item["variant"]: item for item in summaries}
    fixed = by_variant.get("fixed", {})
    structure = by_variant.get("hybrid", {})
    if not fixed or not structure:
        return {"winner": None, "reason": "Недостаточно вариантов для сравнения."}
    fixed_junk = float(fixed.get("junk_avg") or 0)
    structure_junk = float(structure.get("junk_avg") or 0)
    fixed_hits = int(fixed.get("retrieval_hits") or 0)
    structure_hits = int(structure.get("retrieval_hits") or 0)
    if fixed_junk < structure_junk:
        winner, reason = "fixed", "fixed даёт меньше мусорных чанков в среднем."
    elif structure_junk < fixed_junk:
        winner, reason = "structure", "structure даёт меньше мусорных чанков в среднем."
    elif fixed_hits > structure_hits:
        winner, reason = "fixed", "fixed чаще возвращает нужный чанк."
    elif structure_hits > fixed_hits:
        winner, reason = "structure", "structure чаще возвращает нужный чанк."
    else:
        winner, reason = "structure", "Результаты близки; structure сохраняет границы разделов."
    return {
        "winner": winner,
        "reason": reason,
        "fixed": bundle.fixed.status(),
        "structure": bundle.structure.status(),
        "comparison": bundle.comparison,
    }


async def evaluate_all(
    bundle: IndexBundle,
    llm: Completer,
    *,
    candidate_k: int = DEFAULT_CANDIDATE_K,
    top_k: int = DEFAULT_TOP_K,
    threshold: float = DEFAULT_THRESHOLD,
    concurrency: int = 3,
) -> dict[str, Any]:
    """10 вопросов × 5 вариантов: поиск, контекст и ответ LLM."""
    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def rewrite_one(control: ControlQuestion) -> dict[str, Any]:
        async with semaphore:
            return await rewrite_query(llm, control.question)

    rewrites = await asyncio.gather(*(rewrite_one(control) for control in QUESTIONS))
    rewrite_by_id = {
        control.id: rewrite
        for control, rewrite in zip(QUESTIONS, rewrites)
    }

    async def run_one(control: ControlQuestion, variant_id: str) -> dict[str, Any]:
        async with semaphore:
            variant = next(item for item in VARIANTS if item.id == variant_id)
            rewrite = rewrite_by_id.get(control.id)
            search_query = (
                str((rewrite or {}).get("rewritten") or control.question)
                if variant.rewrite
                else control.question
            )
            try:
                found = bundle.search_variant(
                    search_query,
                    variant_id,
                    candidate_k=candidate_k,
                    top_k=top_k,
                    threshold=threshold,
                )
            except Exception as exc:  # noqa: BLE001
                return {
                    "id": control.id,
                    "question": control.question,
                    "variant": variant_id,
                    "label": variant.label,
                    "search_query": search_query,
                    "retrieval": {"hit": False, "rank": None, "junk": None, "candidates": 0},
                    "answer": {"answer": "", "correct": False, "error": str(exc)},
                    "context_chars": 0,
                    "results": [],
                }
            retrieval = evaluate_retrieval(control, found["results"])
            context = build_context(found["results"])
            answer = await _answer(llm, control.question, context=context, control=control)
            return {
                "id": control.id,
                "question": control.question,
                "expected": control.expected,
                "expected_source": control.source,
                "expected_section": control.section,
                "variant": variant_id,
                "label": variant.label,
                "search_query": search_query,
                "rewrite": rewrite if variant.rewrite else None,
                "retrieval": retrieval,
                "candidates_before": found["candidates_before"],
                "candidates_after": found["candidates_after"],
                "context_chars": len(context),
                "results": found["results"],
                "answer": answer,
            }

    tasks = [
        run_one(control, variant.id)
        for control in QUESTIONS
        for variant in VARIANTS
    ]
    rows = await asyncio.gather(*tasks)
    rows = sorted(
        rows,
        key=lambda item: (
            next(
                index for index, variant in enumerate(VARIANTS)
                if variant.id == item["variant"]
            ),
            int(item.get("id") or 0),
        ),
    )
    by_variant: dict[str, list[dict[str, Any]]] = {variant.id: [] for variant in VARIANTS}
    for row in rows:
        by_variant[row["variant"]].append(row)
    summaries = [
        _summary_for(variant.id, variant.label, by_variant[variant.id])
        for variant in VARIANTS
    ]
    return {
        "total": len(QUESTIONS),
        "candidate_k": candidate_k,
        "top_k": top_k,
        "threshold": threshold,
        "rewrites": [
            {
                "id": control.id,
                "original": control.question,
                "rewritten": rewrite_by_id[control.id].get("rewritten"),
                "changed": rewrite_by_id[control.id].get("changed"),
                "error": rewrite_by_id[control.id].get("error"),
            }
            for control in QUESTIONS
        ],
        "variants": summaries,
        "questions": [
            {
                "id": control.id,
                "question": control.question,
                "expected": control.expected,
                "expected_source": control.source,
                "expected_section": control.section,
                "rewrite": rewrite_by_id[control.id],
                "variants": {
                    variant.id: next(
                        item
                        for item in by_variant[variant.id]
                        if item["id"] == control.id
                    )
                    for variant in VARIANTS
                },
            }
            for control in QUESTIONS
        ],
        "chunking": _chunking_verdict(bundle, summaries),
    }
