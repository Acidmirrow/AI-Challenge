"""Тесты урока 21: две стратегии, метаданные, индексы и поиск."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from app import storage
from app.corpus import load_documents
from app.indexer import build_all, comparison, search, status


@pytest.fixture(scope="session", autouse=True)
def data_dir():
    path = Path(tempfile.mkdtemp(prefix="lesson21-tests-"))
    import os

    os.environ["LESSON21_DATA_DIR"] = str(path)
    yield path
    import shutil

    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture(scope="session")
def built(data_dir):
    return build_all()


def test_corpus_has_more_than_twenty_pages() -> None:
    documents = load_documents()
    total = sum(len(document.text) for document in documents)
    assert len(documents) >= 3
    assert total >= 20_000
    assert all(document.source and document.title for document in documents)


def test_both_indexes_are_saved_with_metadata(built) -> None:
    assert built["ok"] is True
    for strategy in storage.STRATEGIES:
        path = storage.db_path(strategy)
        assert path.exists()
        summary = storage.read_summary(strategy)
        assert summary is not None
        assert summary["chunks"] > 0
        assert summary["embedding_dim"] == 384
        chunks = storage.read_chunks(strategy, limit=5)
        assert chunks
        assert {"chunk_id", "source", "title", "section", "size", "has_heading"} <= set(chunks[0])
        assert all(item["chunk_id"].startswith(strategy) for item in chunks)


def test_comparison_reports_sizes_and_broken_context(built) -> None:
    data = comparison()
    assert data["documents"] >= 3
    for strategy in storage.STRATEGIES:
        stats = data["strategies"][strategy]
        assert stats["chunks"] > 0
        assert stats["size_avg"] > 0
        assert stats["size_min"] <= stats["size_avg"] <= stats["size_max"]
        assert "sentence_breaks" in stats
        assert "function_breaks" in stats
        assert "table_list_breaks" in stats
        assert "contextless" in stats
    assert data["strategies"]["fixed"]["chunks"] != data["strategies"]["structure"]["chunks"]
    assert data["strategies"]["structure"]["contextless"] <= data["strategies"]["fixed"]["contextless"]
    assert data["strategies"]["structure"]["sentence_breaks"] < data["strategies"]["fixed"]["sentence_breaks"]
    assert data["strategies"]["structure"]["function_breaks"] <= data["strategies"]["fixed"]["function_breaks"]


def test_search_returns_ranked_chunks_for_both_strategies(built) -> None:
    for strategy in storage.STRATEGIES:
        result = search("оркестрация MCP", strategy, top_k=3)
        assert result["strategy"] == strategy
        assert result["results"]
        assert result["results"][0]["score"] > 0
        assert result["results"][0]["source"]
        assert result["results"][0]["section"]


def test_api_status_and_rebuild() -> None:
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["lesson"] == 21

    response = client.post("/api/index/build", json={})
    assert response.status_code == 200
    assert response.json()["ok"] is True

    chunks = client.get("/api/chunks", params={"strategy": "structure", "limit": 3})
    assert chunks.status_code == 200
    assert chunks.json()["count"] == 3

    found = client.post(
        "/api/search",
        json={"query": "MCP", "strategy": "fixed", "top_k": 2},
    )
    assert found.status_code == 200
    assert found.json()["results"]
