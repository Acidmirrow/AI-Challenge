"""Восстановление неполного вопроса из истории и памяти задачи."""

from __future__ import annotations

import re
from typing import Any

#: Слова, которые сигналят, что предмет вопроса назван раньше.
INCOMPLETE_MARKERS = (
    "так же",
    "туда",
    "сюда",
    "второй",
    "второго",
    "это всё",
    "как это",
    "зачем она",
    "зачем он",
    "обязательно ли",
    "а как",
    "а в",
    "а какой",
    "а какие",
    "а что",
    "а где",
    "а когда",
)

PRONOUN_RE = re.compile(
    r"\b(он|она|оно|они|его|её|ее|это|этот|эта|эти|тот|та|те)\b",
    re.IGNORECASE,
)


def _compact(text: str, limit: int = 700) -> str:
    return " ".join((text or "").split())[:limit]


def _words(text: str) -> list[str]:
    return re.findall(r"[\w-]{2,}", (text or "").lower())


def looks_incomplete(message: str) -> bool:
    """Короткая реплика с местоимением или связкой «а …» считается неполной."""
    value = (message or "").strip()
    lowered = value.lower()
    if any(marker in lowered for marker in INCOMPLETE_MARKERS):
        return True
    return len(_words(value)) <= 5 and bool(PRONOUN_RE.search(value))


def restore_query(
    message: str,
    history: list[dict[str, Any]],
    memory: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Собрать поисковый вопрос из текущей реплики и предыдущего контекста.

    В историю попадают последние реплики пользователя и краткие ответы
    ассистента: там обычно находится предмет, который в текущей фразе заменён
    на «это», «она» или «так же».
    """
    memory = memory or {}
    incomplete = looks_incomplete(message)
    if not incomplete:
        return {
            "query": message.strip(),
            "incomplete": False,
            "reason": "вопрос содержит предмет",
            "used_messages": 0,
        }

    user_turns = [
        _compact(item.get("content", ""), 520)
        for item in history
        if item.get("role") == "user"
    ]
    complete_user_turns = [
        text for text in user_turns if not looks_incomplete(text)
    ]
    topic_turn = complete_user_turns[-1] if complete_user_turns else ""
    assistant_turns = [
        _compact(item.get("content", ""), 520)
        for item in history
        if item.get("role") == "assistant"
    ][-1:]
    sections: list[str] = []
    for item in history[-2:]:
        for source in item.get("sources") or []:
            section = str(source.get("section") or "").strip()
            if section and section not in sections:
                sections.append(section)
    goal = _compact(str(memory.get("goal") or ""), 500)
    constraints = _compact(str(memory.get("constraints") or ""), 300)

    parts: list[str] = []
    if goal:
        parts.append(f"Цель диалога: {goal}.")
    if topic_turn:
        parts.append(f"Тема из предыдущей реплики: {topic_turn}.")
    if assistant_turns:
        parts.append("Последний ответ: " + " / ".join(assistant_turns) + ".")
    if sections:
        parts.append("Темы последних источников: " + "; ".join(sections[:4]) + ".")
    if constraints:
        parts.append(f"Ограничения: {constraints}.")
    parts.append(f"Текущий вопрос: {message.strip()}")
    query = " ".join(parts)[:2_600]
    return {
        "query": query,
        "incomplete": True,
        "reason": "неполный вопрос: предмет восстановлен из истории",
        "used_messages": (1 if topic_turn else 0) + len(assistant_turns),
        "source_sections": sections[:4],
    }
