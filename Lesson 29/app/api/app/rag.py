"""RAG урока 28: ответ, источники, цитаты и режим «не знаю»."""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from .citations import (
    build_context,
    normalize_source_id,
    parse_json_object,
    public_source,
    result_source_id,
    validate_quotes,
    validate_sources,
)
from .llm import LLMAnswer, LLMError
from .questions import QUESTIONS, ControlQuestion
from .retrieval import (
    DEFAULT_CANDIDATE_K,
    DEFAULT_THRESHOLD,
    DEFAULT_TOP_K,
    VARIANT_BY_ID,
    IndexBundle,
    answer_score,
    evaluate_retrieval,
)

SYSTEM_CITATIONS = """Ты — ассистент с обязательным цитированием.
Отвечай только по предоставленным фрагментам и верни ТОЛЬКО JSON-объект без markdown:
{"answer": "краткий ответ по-русски", "sources": [{"source_id": "S1"}], "quotes": [{"source_id": "S1", "text": "дословная цитата из фрагмента"}]}

Правила:
1. В sources указывай только фрагменты, на которые действительно опираешься.
2. В quotes копируй текст из фрагмента дословно; не пересказывай и не исправляй.
3. Если ответа во фрагментах нет, верни: {"answer": "Не знаю. В предоставленных фрагментах нет ответа. Уточните вопрос.", "sources": [], "quotes": []}.
4. Не добавляй знания из памяти и не придумывай фактов, которых нет в фрагментах.
5. Каждая цитата — одна короткая дословная фраза до 300 символов, не весь абзац. Ответ — не длиннее 5 предложений."""

REFUSAL_TEXT = (
    "Не знаю. В базе недостаточно релевантного контекста по этому вопросу. "
    "Уточните формулировку или тему."
)

REFUSAL_MARKERS = (
    "не знаю",
    "не могу ответить",
    "нет информации",
    "недостаточно",
    "уточните",
    "в базе нет",
    "в предоставленных фрагментах нет",
    "ответа нет",
    "не содержится",
    "отсутств",
    "не описа",
)


class Completer(Protocol):
    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 900,
        temperature: float = 0.1,
    ) -> LLMAnswer: ...


def is_refusal(answer: str) -> bool:
    value = (answer or "").lower()
    return any(marker in value for marker in REFUSAL_MARKERS)


def _messages(question: str, context: str, memory_note: str = "") -> list[dict[str, str]]:
    memory_block = f"\n\nПамять задачи:\n{memory_note}" if memory_note else ""
    return [
        {"role": "system", "content": SYSTEM_CITATIONS},
        {
            "role": "user",
            "content": (
                "Фрагменты базы с идентификаторами источников:\n\n"
                f"{context}\n\n"
                f"Вопрос: {question}{memory_block}\n\n"
                "Верни только JSON по схеме."
            ),
        },
    ]


async def _ask_llm(
    llm: Completer,
    question: str,
    *,
    context: str,
    memory_note: str = "",
) -> dict[str, Any]:
    try:
        response = await llm.complete(
            _messages(question, context, memory_note),
            max_tokens=1_800,
            temperature=0.1,
        )
    except LLMError as exc:
        return {
            "text": "",
            "parsed": None,
            "parse_error": str(exc),
            "usage": {},
            "elapsed_ms": 0,
            "error": str(exc),
        }
    parsed, parse_error = parse_json_object(response.text)
    return {
        "text": response.text,
        "parsed": parsed,
        "parse_error": parse_error,
        "usage": response.usage,
        "elapsed_ms": response.elapsed_ms,
        "error": None,
    }


def _model_answer(result: dict[str, Any]) -> str:
    parsed = result.get("parsed") or {}
    answer = str(parsed.get("answer") or "").strip()
    if answer:
        return answer
    # Если модель не вернула JSON, сохраняем текст как диагностический ответ,
    # но validation всё равно покажет отсутствие sources/quotes.
    return str(result.get("text") or "").strip()


def _verification_payload(
    control: ControlQuestion | None,
    answer: str,
    sources: list[dict[str, Any]],
    quotes: list[dict[str, Any]],
    context: str,
) -> dict[str, Any]:
    quotes_total = len(quotes)
    quotes_verified = sum(1 for quote in quotes if quote.get("verified"))
    refusal = is_refusal(answer)
    payload: dict[str, Any] = {
        "sources_present": bool(sources),
        "quotes_present": bool(quotes),
        "quotes_total": quotes_total,
        "quotes_verified": quotes_verified,
        "quotes_unverified": quotes_total - quotes_verified,
        "refused": refusal,
        "answer_supported": None,
        "fabricated": False,
    }
    if control is not None and not control.is_trap:
        quote_context = "\n".join(
            str(quote.get("text") or "")
            for quote in quotes
            if quote.get("verified")
        )
        answer_check = answer_score(control, answer, context=quote_context or context)
        payload["answer_supported"] = bool(
            answer_check["correct"] and quotes_verified > 0 and not refusal
        )
        payload["answer_check"] = answer_check
    elif control is not None:
        payload["fabricated"] = bool(
            answer and not refusal and not result_is_error(answer)
        )
    return payload


def result_is_error(answer: str) -> bool:
    """Пустой/служебный ответ не считается сочинённым фактом."""
    return not bool((answer or "").strip())


async def ask_question(
    bundle: IndexBundle,
    llm: Completer,
    question: str,
    *,
    candidate_k: int = DEFAULT_CANDIDATE_K,
    top_k: int = DEFAULT_TOP_K,
    threshold: float = DEFAULT_THRESHOLD,
    control: ControlQuestion | None = None,
    memory_note: str = "",
) -> dict[str, Any]:
    variant = VARIANT_BY_ID["hybrid"]
    found = bundle.structure.search_variant(
        question,
        variant,
        candidate_k=candidate_k,
        top_k=top_k,
        threshold=threshold,
    )
    results = found["results"]
    best_score = max((float(item.get("combined_score") or 0) for item in results), default=0.0)
    gate_triggered = not results or best_score < threshold
    by_id = result_source_id(results)
    context = build_context(results)
    retrieval = (
        evaluate_retrieval(control, results)
        if control is not None and not control.is_trap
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

    if gate_triggered:
        answer = REFUSAL_TEXT
        sources: list[dict[str, Any]] = []
        quotes: list[dict[str, Any]] = []
        model_result = {
            "text": "",
            "parsed": None,
            "parse_error": None,
            "usage": {},
            "elapsed_ms": 0,
            "error": None,
        }
    else:
        model_result = await _ask_llm(
            llm, question, context=context, memory_note=memory_note
        )
        answer = _model_answer(model_result)
        parsed = model_result.get("parsed") or {}
        sources = validate_sources(parsed.get("sources"), by_id)
        quotes = validate_quotes(parsed.get("quotes"), by_id)
        if not sources:
            # Если модель дала валидную цитату, но забыла sources, показываем
            # источник из цитаты; это не скрывает ошибку формата — metrics
            # sources_present всё равно основан на итоговом списке.
            for quote in quotes:
                source_id = quote.get("source_id")
                if source_id in by_id:
                    sources.append(public_source(source_id, by_id[source_id]))

    verification = _verification_payload(
        control, answer, sources, quotes, context
    )
    verification["gate_triggered"] = gate_triggered
    verification["parse_error"] = model_result.get("parse_error")
    verification["llm_error"] = model_result.get("error")
    return {
        "question": question,
        "id": control.id if control else None,
        "kind": control.kind if control else "custom",
        "expected": control.expected if control else None,
        "expected_source": control.source if control else None,
        "expected_section": control.section if control else None,
        "candidate_k": candidate_k,
        "top_k": top_k,
        "threshold": threshold,
        "relevance_score": round(best_score, 5),
        "gate_triggered": gate_triggered,
        "retrieval": retrieval,
        "results": results,
        "context_chars": len(context),
        "sources": sources,
        "quotes": quotes,
        "verification": verification,
        "answer": answer,
        "raw_answer": model_result.get("text"),
        "usage": model_result.get("usage") or {},
        "elapsed_ms": model_result.get("elapsed_ms") or 0,
        "error": model_result.get("error"),
    }


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    controls = [row for row in rows if row.get("kind") == "control"]
    traps = [row for row in rows if row.get("kind") == "trap"]
    quote_total = sum(len(row.get("quotes") or []) for row in controls)
    quote_verified = sum(
        1
        for row in controls
        for quote in (row.get("quotes") or [])
        if quote.get("verified")
    )
    quote_unverified = quote_total - quote_verified
    return {
        "total": len(rows),
        "controls": len(controls),
        "traps": len(traps),
        "control_sources_present": sum(
            1 for row in controls if (row.get("sources") or [])
        ),
        "control_quotes_present": sum(
            1 for row in controls if (row.get("quotes") or [])
        ),
        "control_answer_supported": sum(
            1 for row in controls if (row.get("verification") or {}).get("answer_supported")
        ),
        "quote_total": quote_total,
        "quote_verified": quote_verified,
        "quote_unverified": quote_unverified,
        "quote_unverified_rate": (
            round(quote_unverified / quote_total, 3) if quote_total else 0.0
        ),
        "trap_refused": sum(
            1 for row in traps if (row.get("verification") or {}).get("refused")
        ),
        "trap_fabricated": sum(
            1 for row in traps if (row.get("verification") or {}).get("fabricated")
        ),
        "trap_fabricated_rate": (
            round(
                sum(1 for row in traps if (row.get("verification") or {}).get("fabricated"))
                / len(traps),
                3,
            )
            if traps
            else 0.0
        ),
        "gate_refusals": sum(1 for row in rows if row.get("gate_triggered")),
        "llm_errors": sum(1 for row in rows if row.get("error") or (row.get("verification") or {}).get("llm_error")),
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
    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def one(control: ControlQuestion) -> dict[str, Any]:
        async with semaphore:
            try:
                return await ask_question(
                    bundle,
                    llm,
                    control.question,
                    candidate_k=candidate_k,
                    top_k=top_k,
                    threshold=threshold,
                    control=control,
                )
            except Exception as exc:  # noqa: BLE001
                return {
                    "id": control.id,
                    "kind": control.kind,
                    "question": control.question,
                    "expected": control.expected,
                    "answer": "",
                    "sources": [],
                    "quotes": [],
                    "gate_triggered": False,
                    "relevance_score": 0.0,
                    "retrieval": {},
                    "results": [],
                    "context_chars": 0,
                    "verification": {
                        "sources_present": False,
                        "quotes_present": False,
                        "quotes_total": 0,
                        "quotes_verified": 0,
                        "quotes_unverified": 0,
                        "refused": False,
                        "answer_supported": False,
                        "fabricated": False,
                        "llm_error": str(exc),
                    },
                    "error": str(exc),
                }

    rows = await asyncio.gather(*(one(control) for control in QUESTIONS))
    rows.sort(key=lambda row: int(row.get("id") or 0))
    return {
        "candidate_k": candidate_k,
        "top_k": top_k,
        "threshold": threshold,
        "summary": _summary(rows),
        "questions": rows,
    }
