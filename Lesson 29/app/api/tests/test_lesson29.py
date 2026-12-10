"""Дымовые тесты API урока 29."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health_reports_lesson_29() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["lesson"] == 29
    assert payload["chunks"]["structure"] > 0
    assert "local" in payload


def test_lesson_contract() -> None:
    with TestClient(app) as client:
        response = client.get("/api/lesson")
    assert response.status_code == 200
    assert response.json()["lesson"] == 29
    assert response.json()["metric"] == "верных ответов / RAM / tok/s / TTFT"
