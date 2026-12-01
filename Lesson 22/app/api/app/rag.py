"""RAG-пайплайн урока 22: поиск → контекст → LLM и сравнение режимов."""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from .llm import LLMAnswer, LLMClient, LLMError
from .questions import QUESTIONS, ControlQuestion, question_by_id
from .retrieval import (
    DEFAULT_TOP_K,
    RetrievalIndex,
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

SYSTEM_PLAIN = (
    "Ты — ассистент без доступа к базе документов. Ответь на вопрос по своим знаниям. "
    "Если ты не уверен, честно скажи об этом. Отвечай по-русски, кратко и по делу."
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


def _plain_messages(question: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_PLAIN},
        {"role": "user", "content": question},
    ]


async def _answer(
    llm: Completer,
    question: str,
    *,
    mode: str,
    context: str = "",
    control: ControlQuestion | None = None,
) -> dict[str, Any]:
    messages = _rag_messages(question, context) if mode == "rag" else _plain_messages(question)
    result = await llm.complete(messages, max_tokens=700, temperature=0.1)
    payload: dict[str, Any] = {
        "answer": result.text,
        "elapsed_ms": result.elapsed_ms,
        "usage": result.usage,
    }
    if control is not None:
        payload.update(answer_score(control, result.text))
    return payload


async def ask_question(
    index: RetrievalIndex,
    llm: Completer,
    question: str,
    *,
    top_k: int = DEFAULT_TOP_K,
    mode: str = "both",
    control: ControlQuestion | None = None,
) -> dict[str, Any]:
    """Один вопрос: поиск, ответ без RAG и/или с RAG."""
    if mode not in {"both", "rag", "no_rag"}:
        raise ValueError(f"Неизвестный режим: {mode}")
    results = index.search(question, top_k)
    retrieval = (
        evaluate_retrieval(control, results)
        if control is not None
        else {
            "expected_source": None,
            "expected_section": None,
            "hit": None,
            "rank": None,
            "matched_terms": [],
            "matched_chunk_id": None,
            "candidates": len(results),
        }
    )
    context = build_context(results)
    payload: dict[str, Any] = {
        "question": question,
        "mode": mode,
        "top_k": top_k,
        "retrieval": retrieval,
        "context_chars": len(context),
        "results": results,
        "no_rag": None,
        "rag": None,
    }
    if control is not None:
        payload.update(
            {
                "id": control.id,
                "expected": control.expected,
                "expected_source": control.source,
                "expected_section": control.section,
            }
        )
    if mode in {"both", "no_rag"}:
        payload["no_rag"] = await _answer(llm, question, mode="plain", control=control)
    if mode in {"both", "rag"}:
        payload["rag"] = await _answer(
            llm, question, mode="rag", context=context, control=control
        )
    return payload


def _classify(item: dict[str, Any]) -> str:
    retrieval = item.get("retrieval") or {}
    rag = item.get("rag") or {}
    if not retrieval.get("hit"):
        return "retrieval_miss"
    if not rag.get("correct"):
        return "generation_miss"
    return "ok"


async def evaluate_all(
    index: RetrievalIndex,
    llm: Completer,
    *,
    top_k: int = DEFAULT_TOP_K,
    concurrency: int = 3,
) -> dict[str, Any]:
    """Прогнать 10 вопросов в обоих режимах и собрать разбор ошибок."""
    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def run_one(control: ControlQuestion) -> dict[str, Any]:
        async with semaphore:
            try:
                item = await ask_question(
                    index,
                    llm,
                    control.question,
                    top_k=top_k,
                    mode="both",
                    control=control,
                )
            except LLMError as exc:
                return {
                    "id": control.id,
                    "question": control.question,
                    "expected": control.expected,
                    "expected_source": control.source,
                    "expected_section": control.section,
                    "retrieval": {"hit": False, "rank": None, "candidates": 0},
                    "no_rag": {"answer": "", "correct": False, "error": str(exc)},
                    "rag": {"answer": "", "correct": False, "error": str(exc)},
                    "verdict": "llm_error",
                }
            item["verdict"] = _classify(item)
            return item

    rows = await asyncio.gather(*(run_one(control) for control in QUESTIONS))
    rows = sorted(rows, key=lambda item: int(item.get("id") or 0))

    rag_correct = sum(1 for item in rows if (item.get("rag") or {}).get("correct"))
    no_rag_correct = sum(1 for item in rows if (item.get("no_rag") or {}).get("correct"))
    retrieval_hits = sum(1 for item in rows if (item.get("retrieval") or {}).get("hit"))
    retrieval_misses = len(rows) - retrieval_hits
    generation_misses = sum(1 for item in rows if item.get("verdict") == "generation_miss")
    llm_errors = sum(1 for item in rows if item.get("verdict") == "llm_error")
    return {
        "total": len(rows),
        "top_k": top_k,
        "summary": {
            "rag_correct": rag_correct,
            "no_rag_correct": no_rag_correct,
            "rag_accuracy": round(rag_correct / len(rows), 3) if rows else 0,
            "no_rag_accuracy": round(no_rag_correct / len(rows), 3) if rows else 0,
            "retrieval_hits": retrieval_hits,
            "retrieval_misses": retrieval_misses,
            "generation_misses": generation_misses,
            "llm_errors": llm_errors,
            "rag_only": sum(
                1
                for item in rows
                if (item.get("rag") or {}).get("correct")
                and not (item.get("no_rag") or {}).get("correct")
            ),
            "no_rag_only": sum(
                1
                for item in rows
                if (item.get("no_rag") or {}).get("correct")
                and not (item.get("rag") or {}).get("correct")
            ),
            "both_correct": sum(
                1
                for item in rows
                if (item.get("rag") or {}).get("correct")
                and (item.get("no_rag") or {}).get("correct")
            ),
        },
        "questions": rows,
    }
