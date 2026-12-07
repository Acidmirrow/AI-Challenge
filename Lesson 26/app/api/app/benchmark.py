"""Наборы промптов и чтение сохранённых замеров урока 26."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .local_llm import LocalLLM


PROMPTS: tuple[dict[str, Any], ...] = (
    {
        "id": "P1",
        "difficulty": "простой",
        "title": "Один факт",
        "prompt": "Ответь одним словом: столица Франции?",
        "max_tokens": 1024,
    },
    {
        "id": "P2",
        "difficulty": "средний",
        "title": "Объяснение",
        "prompt": (
            "В трёх предложениях объясни разницу между SDLC и PDLC. "
            "Не используй вводных фраз."
        ),
        "max_tokens": 4096,
    },
    {
        "id": "P3",
        "difficulty": "сложный",
        "title": "План под ограничения",
        "prompt": (
            "Ты архитектор. На ноутбуке 24 ГБ RAM нужно запустить локальную LLM. "
            "Перечисли пять проверок бюджета памяти и объясни, что измерять до "
            "запуска и во время генерации. Ответь коротким списком."
        ),
        "max_tokens": 4096,
    },
)


def _long_prompt() -> str:
    facts = [
        f"{index}. Перед запуском локальной модели проверь свободную RAM, "
        f"размер весов, слот KV-кэша и запас под ОС."
        for index in range(1, 61)
    ]
    return (
        "Ниже — технический чек-лист. Прочитай его и назови один главный риск.\n\n"
        + "\n".join(facts)
        + "\n\nОтветь одним предложением."
    )


async def run_three(llm: LocalLLM) -> list[dict[str, Any]]:
    rows = []
    for item in PROMPTS:
        result = await llm.chat(
            item["prompt"],
            max_tokens=int(item["max_tokens"]),
            temperature=0.2,
        )
        rows.append({**item, **result})
    return rows


async def run_short_long(llm: LocalLLM) -> list[dict[str, Any]]:
    rows = []
    pairs = (
        ("короткий", "Назови один риск локальной LLM на ноутбуке.", 1024),
        ("длинный", _long_prompt(), 1024),
    )
    for label, prompt, max_tokens in pairs:
        result = await llm.chat(prompt, max_tokens=max_tokens, temperature=0.2)
        rows.append(
            {
                "label": label,
                "prompt_chars": len(prompt),
                **result,
            }
        )
    return rows


async def run_full(llm: LocalLLM) -> dict[str, Any]:
    return {
        "three_prompts": await run_three(llm),
        "short_vs_long": await run_short_long(llm),
    }


def read_measurements(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "available": False,
            "path": str(path),
            "message": "Файл замеров ещё не создан; выполните хост-замер.",
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "available": False,
            "path": str(path),
            "message": f"Не удалось прочитать замеры: {exc}",
        }
    payload["available"] = True
    payload["path"] = str(path)
    return payload
