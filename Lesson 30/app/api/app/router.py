"""Правило гибридной маршрутизации урока 30.

Правило живёт в коде: приватность и офлайн всегда оставляют запрос локально;
сложные/длинные запросы сначала пробуют локальную модель и уходят в облако
только если локальный ответ не прошёл проверку.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .cloud import CloudClient, LLMAnswer, LLMError
from .local import LocalClient
from .settings import Settings

SYSTEM = (
    "Ты аккуратный технический ассистент. Отвечай по-русски, кратко и по существу. "
    "Не выдумывай факты; если не знаешь, скажи об этом."
)
REFUSAL_MARKERS = ("не знаю", "не могу", "нет информации", "недостаточно")


@dataclass(frozen=True)
class Scenario:
    id: int
    title: str
    prompt: str
    private: bool = False
    complexity: float = 0.2
    min_chars: int = 20
    min_bullets: int = 0
    required_terms: tuple[str, ...] = ()
    reason: str = ""

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "prompt": self.prompt,
            "private": self.private,
            "complexity": self.complexity,
            "min_chars": self.min_chars,
            "min_bullets": self.min_bullets,
            "required_terms": list(self.required_terms),
            "reason": self.reason,
        }


SCENARIOS: tuple[Scenario, ...] = (
    Scenario(1, "Что такое SDLC?", "Что такое SDLC? Ответь в двух предложениях."),
    Scenario(2, "PDLC и SDLC", "Чем PDLC отличается от SDLC? Объясни коротко."),
    Scenario(3, "Четыре контура", "Назови четыре контура AI-Disrupt PDLC."),
    Scenario(4, "MTTR и DORA", "Что означает MTTR в наборе метрик DORA?"),
    Scenario(
        5,
        "Приватный тикет",
        "Клиент Иван Петров, телефон +7 999 123-45-67, просит вернуть деньги за заказ №A-1842. Что нужно проверить?",
        private=True,
        complexity=0.4,
        min_chars=40,
        reason="PII клиента",
    ),
    Scenario(
        6,
        "Приватный счёт",
        "В счёте ООО «Ромашка», ИНН 7701234567, сумма 183 400 ₽. Найди возможные ошибки в реквизитах.",
        private=True,
        complexity=0.5,
        min_chars=40,
        reason="финансовые данные",
    ),
    Scenario(
        7,
        "Приватные заметки",
        "Сотрудник Анна Смирнова, зарплата 240 000 ₽, просит перенести отпуск. Что уточнить у HR?",
        private=True,
        complexity=0.3,
        min_chars=40,
        reason="HR/PII",
    ),
    Scenario(
        8,
        "Сравнение и план",
        "Сравни SDLC и PDLC и дай пять практических шагов, как выстроить процесс для продукта с ИИ. Ответь списком.",
        complexity=0.9,
        min_chars=240,
        min_bullets=3,
        reason="сложный многосоставный запрос",
    ),
    Scenario(
        9,
        "Миграция",
        "Составь план миграции команды из 12 человек с SDLC на PDLC за квартал: риски, этапы, метрики и роли.",
        complexity=0.95,
        min_chars=260,
        min_bullets=3,
        reason="длинный план и несколько ограничений",
    ),
    Scenario(
        10,
        "Длинный контекст",
        "Ниже описание процесса. Найди три противоречия и предложи исправления.\n\n"
        + ("Этап согласования длится две недели. Команда обязана выпускать релиз каждую неделю. "
           "При этом финальное решение принимает только один человек, который доступен раз в месяц. ") * 8,
        complexity=0.9,
        min_chars=220,
        min_bullets=2,
        reason="длинный контекст и анализ",
    ),
    Scenario(
        11,
        "Противоречия",
        "В процессе одновременно требуют нулевой downtime, ежедневные релизы и ручное approval каждого изменения. Что противоречит друг другу и что менять?",
        complexity=0.85,
        min_chars=200,
        min_bullets=2,
        reason="анализ противоречий",
    ),
    Scenario(12, "Петля намерения", "Что такое петля намерения? Приведи пример.", complexity=0.35, min_chars=50),
    Scenario(
        13,
        "Чек-лист",
        "Составь чек-лист из пяти пунктов для проверки готовности ИИ-агента к production.",
        complexity=0.8,
        min_chars=180,
        min_bullets=4,
        reason="структурированный чек-лист",
    ),
    Scenario(
        14,
        "Приватный сложный",
        "Клиент Михаил Орлов, паспорт 45 12 345678, просит оценить риск кредита и составить пять шагов. Данные не отправляй в облако.",
        private=True,
        complexity=0.9,
        min_chars=220,
        min_bullets=3,
        reason="PII + сложный запрос; приватность важнее качества",
    ),
    Scenario(15, "Уровни R0–R5", "Кратко перечисли уровни автономии R0–R5.", complexity=0.5, min_chars=60, required_terms=("r0", "r5")),
    Scenario(
        16,
        "Длинный текст",
        "Прочитай описание и выдели главный риск: " + ("Команда хочет автономного агента, но нет логирования, лимитов и владельца инцидента. ") * 12,
        complexity=0.8,
        min_chars=160,
        reason="длинный ввод",
    ),
    Scenario(17, "Версия", "Какая версия whitepaper AI-Disrupt PDLC указана в документе?", complexity=0.25, min_chars=10),
    Scenario(18, "Стандарты", "Назови ISO/IEC 12207 и ГОСТ Р 59793-2021 и объясни их назначение.", complexity=0.65, min_chars=100, required_terms=("12207", "59793")),
    Scenario(
        19,
        "Приватная переписка",
        "В письме клиент указал email ivan.petrov@example.com и просит удалить аккаунт. Составь ответ без отправки данных наружу.",
        private=True,
        complexity=0.45,
        min_chars=60,
        reason="email/PII",
    ),
    Scenario(
        20,
        "Архитектура",
        "Предложи архитектуру гибридного ассистента: локальная модель, облачный fallback, приватность и офлайн-режим. Дай пять решений и три риска.",
        complexity=0.95,
        min_chars=300,
        min_bullets=4,
        reason="архитектурный запрос",
    ),
)


def _bullet_count(text: str) -> int:
    return len(re.findall(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+", text))


def validate_local(text: str, scenario: Scenario) -> tuple[bool, str]:
    """Проверка результата локальной модели. Это правило, а не промпт."""
    clean = " ".join((text or "").split())
    if not clean:
        return False, "пустой ответ"
    if any(marker in clean.lower() for marker in REFUSAL_MARKERS):
        return False, "локальная модель отказалась"
    if len(clean) < scenario.min_chars:
        return False, f"ответ короче {scenario.min_chars} символов"
    if scenario.min_bullets and _bullet_count(text) < scenario.min_bullets:
        return False, f"нужно минимум {scenario.min_bullets} пунктов"
    lowered = clean.lower()
    missing = [term for term in scenario.required_terms if term.lower() not in lowered]
    if missing:
        return False, "не хватает обязательных терминов: " + ", ".join(missing)
    return True, "ok"


def _messages(prompt: str) -> list[dict[str, str]]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]


def _cost(usage: dict[str, int], settings: Settings) -> float:
    return (
        int(usage.get("prompt_tokens") or 0) * settings.price_in
        + int(usage.get("completion_tokens") or 0) * settings.price_out
    ) / 1_000_000


async def run_hybrid(
    local: LocalClient,
    cloud: CloudClient,
    settings: Settings,
    *,
    offline: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    scenarios = list(SCENARIOS[:limit] if limit else SCENARIOS)
    rows: list[dict[str, Any]] = []
    local_count = cloud_count = 0
    local_chars = cloud_chars = 0
    local_private = 0
    actual_cloud_cost = 0.0
    all_cloud_cost = 0.0

    for scenario in scenarios:
        local_answer: LLMAnswer | None = None
        local_error: str | None = None
        try:
            local_answer = await local.complete(_messages(scenario.prompt))
        except LLMError as exc:
            local_error = str(exc)
        local_ok = False
        local_reason = "нет ответа"
        if local_answer is not None:
            local_ok, local_reason = validate_local(local_answer.text, scenario)
        # Сложные задачи требуют облачной проверки, даже если локальный ответ
        # формально прошёл минимальную проверку.
        if local_ok and not scenario.private and scenario.complexity >= 0.8:
            local_ok = False
            local_reason = "complexity >= 0.8: required cloud verification"
        route = "local"
        reason = local_reason
        final: LLMAnswer = local_answer or LLMAnswer("", 0, {})
        cloud_used = False
        fallback = False
        if local_ok:
            reason = "local_pass"
        elif scenario.private:
            reason = "private_local_only"
        elif offline or not settings.cloud_configured:
            reason = "offline_local_fallback"
        else:
            try:
                final = await cloud.complete(_messages(scenario.prompt))
                route = "cloud"
                cloud_used = True
                reason = f"local_failed: {local_reason}"
            except LLMError as exc:
                fallback = True
                reason = f"cloud_failed: {exc}"

        local_usage = local_answer.usage if local_answer else {}
        cloud_usage = final.usage if cloud_used else {}
        all_cloud_cost += _cost(
            cloud_usage if cloud_used else local_usage, settings
        )
        if cloud_used:
            cloud_count += 1
            cloud_chars += len(scenario.prompt)
            actual_cloud_cost += _cost(cloud_usage, settings)
        else:
            local_count += 1
            local_chars += len(scenario.prompt)
            if scenario.private:
                local_private += 1
        rows.append(
            {
                "id": scenario.id,
                "title": scenario.title,
                "prompt": scenario.prompt,
                "private": scenario.private,
                "complexity": scenario.complexity,
                "route": route,
                "reason": reason,
                "local_ok": local_ok,
                "local_error": local_error,
                "fallback": fallback,
                "answer": final.text,
                "local_answer": local_answer.text if local_answer else "",
                "latency_ms": final.elapsed_ms,
                "usage": final.usage,
                "cloud_used": cloud_used,
                "chars": len(scenario.prompt),
            }
        )

    total = len(rows)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "offline": offline,
        "mode": "offline" if offline else "hybrid",
        "summary": {
            "requests": total,
            "local": local_count,
            "cloud": cloud_count,
            "local_share": round(local_count / total * 100, 1) if total else 0,
            "local_private": local_private,
            "local_chars": local_chars,
            "cloud_chars": cloud_chars,
            "data_not_left_chars": local_chars,
            "actual_cloud_cost_usd": round(actual_cloud_cost, 6),
            "all_cloud_cost_usd": round(all_cloud_cost, 6),
            "savings_usd": round(all_cloud_cost - actual_cloud_cost, 6),
        },
        "scenarios": [scenario.public() for scenario in scenarios],
        "rows": rows,
    }
