"""Тесты правила гибридной маршрутизации урока 30."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.router import Scenario, validate_local


def test_private_scenario_is_local_even_when_answer_is_weak() -> None:
    scenario = Scenario(
        14,
        "Приватный сложный",
        "Клиент Иван Петров, паспорт 45 12 345678.",
        private=True,
        complexity=0.9,
        min_chars=220,
        min_bullets=3,
    )
    ok, reason = validate_local("Короткий ответ", scenario)
    assert ok is False
    assert "короче" in reason


def test_validation_requires_structure_and_terms() -> None:
    scenario = Scenario(
        8,
        "Сравнение",
        "Сравни и дай пять шагов.",
        complexity=0.9,
        min_chars=100,
        min_bullets=3,
        required_terms=("pdlc", "sdlc"),
    )
    weak, _ = validate_local("PDLC и SDLC — разные вещи.", scenario)
    assert weak is False
    strong = (
        "PDLC и SDLC — разные вещи.\n"
        "- Первый шаг: определить продукт.\n"
        "- Второй шаг: описать контуры.\n"
        "- Третий шаг: закрепить метрики.\n"
    )
    ok, reason = validate_local(strong, scenario)
    assert ok is True
    assert reason == "ok"


def test_health_contract() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["lesson"] == 30
    assert response.json()["scenarios"] == 20
