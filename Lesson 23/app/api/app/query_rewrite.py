"""Переформулировка вопроса в поисковый запрос через ту же LLM."""

from __future__ import annotations

from typing import Any, Protocol

from .lexical import tokenize
from .llm import LLMAnswer, LLMError

SYSTEM_REWRITE = (
    "Ты переписываешь вопрос пользователя в короткий поисковый запрос по базе "
    "документов. Сохрани точные имена, аббревиатуры, коды, номера стандартов и "
    "версий. Не отвечай на вопрос, не добавляй пояснений: верни только одну "
    "строку поискового запроса на русском языке."
)


class Completer(Protocol):
    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 700,
        temperature: float = 0.1,
    ) -> LLMAnswer: ...


async def rewrite_query(llm: Completer, question: str) -> dict[str, Any]:
    messages = [
        {"role": "system", "content": SYSTEM_REWRITE},
        {"role": "user", "content": question},
    ]
    try:
        result = await llm.complete(messages, max_tokens=100, temperature=0.0)
    except LLMError as exc:
        return {
            "original": question,
            "rewritten": question,
            "changed": False,
            "error": str(exc),
            "usage": {},
        }
    rewritten = " ".join((result.text or "").split()).strip(" \"'«»")
    fallback_reason: str | None = None
    if not rewritten:
        fallback_reason = "модель вернула пустой запрос"
    elif len(rewritten) > 500:
        fallback_reason = "запрос слишком длинный"
    elif len(question.split()) > 1 and len(rewritten.split()) < 2:
        fallback_reason = "запрос слишком короткий и потерял смысл"
    else:
        original_tokens = set(tokenize(question))
        rewritten_tokens = set(tokenize(rewritten))
        if len(original_tokens) >= 4 and len(original_tokens & rewritten_tokens) < max(
            1, len(original_tokens) // 3
        ):
            fallback_reason = "запрос потерял ключевые слова вопроса"
    if fallback_reason:
        rewritten = question
    return {
        "original": question,
        "rewritten": rewritten,
        "changed": rewritten.strip().lower() != question.strip().lower(),
        "fallback_reason": fallback_reason,
        "usage": result.usage,
        "elapsed_ms": result.elapsed_ms,
        "error": None,
    }
