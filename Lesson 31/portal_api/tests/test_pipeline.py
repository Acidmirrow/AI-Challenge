"""Тесты локального пульта урока 31 в dry-run режиме."""

from __future__ import annotations

import json
import os
import time

os.environ["PIPELINE_DRY_RUN"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def _wait(client: TestClient, job_id: str) -> dict:
    for _ in range(80):
        payload = client.get(f"/api/pipeline/jobs/{job_id}").json()
        if payload["status"] in {"done", "failed"}:
            return payload
        time.sleep(0.05)
    raise AssertionError("pipeline did not finish")


def test_health_and_status_are_safe() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["service"] == "personal-notion-pipeline"
        status = client.get("/api/status")
        assert status.status_code == 200
        body = status.json()
        assert body["branch"] == "main"
        assert body["repo_ready"] is True
        assert "dry_run" in body
        assert "/Users/" not in json.dumps(body)
        assert "boris" not in json.dumps(body).lower()


def test_sync_pipeline_dry_run_and_confirmation() -> None:
    with TestClient(app) as client:
        denied = client.post("/api/pipeline/run", json={"action": "sync", "confirm": False})
        assert denied.status_code == 400
        started = client.post("/api/pipeline/run", json={"action": "sync", "confirm": True})
        assert started.status_code == 200
        payload = _wait(client, started.json()["id"])
        assert payload["status"] == "done"
        assert payload["result"]["dry_run"] is True
        names = [stage["name"] for stage in payload["stages"]]
        assert "Проверка репозитория" in names
        assert "Push в origin" in names
        assert "/Users/" not in json.dumps(payload)


def test_deploy_pipeline_dry_run() -> None:
    with TestClient(app) as client:
        started = client.post("/api/pipeline/run", json={"action": "deploy", "confirm": True})
        assert started.status_code == 200
        payload = _wait(client, started.json()["id"])
        assert payload["status"] == "done"
        assert payload["result"]["conclusion"] == "dry-run"
        assert "Запуск workflow" in [stage["name"] for stage in payload["stages"]]


def test_rebuild_pipeline_dry_run() -> None:
    with TestClient(app) as client:
        started = client.post("/api/pipeline/run", json={"action": "rebuild", "confirm": True})
        assert started.status_code == 200
        payload = _wait(client, started.json()["id"])
        assert payload["status"] == "done"
        assert payload["result"]["dry_run"] is True
        names = [stage["name"] for stage in payload["stages"]]
        assert "Удаление приложения" in names
        assert "Проверка health" in names
