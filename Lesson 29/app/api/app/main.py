"""API урока 29: результаты оптимизации локальной LLM."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .retrieval import get_bundle
from .settings import Settings

settings = Settings.load()
RESULT_PATH = settings.data_dir / "benchmark29.json"


def _load_result() -> dict[str, Any] | None:
    if not RESULT_PATH.is_file():
        return None
    try:
        payload = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        get_bundle()
    except Exception:  # noqa: BLE001
        pass
    yield


app = FastAPI(title="AI Challenge · Lesson 29 Local Optimization", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    try:
        bundle = get_bundle()
        chunks = {"fixed": len(bundle.fixed.chunks), "structure": len(bundle.structure.chunks)}
    except Exception:  # noqa: BLE001
        chunks = {"fixed": 0, "structure": 0}
    local: dict[str, Any] = {
        "base_url": settings.local_base_url,
        "reachable": False,
        "models": [],
        "error": None,
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{settings.local_base_url}/models")
        response.raise_for_status()
        local["reachable"] = True
        local["models"] = [str(item.get("id")) for item in response.json().get("data") or []]
    except Exception as exc:  # noqa: BLE001
        local["error"] = str(exc)
    result = _load_result()
    return {
        "status": "ok",
        "lesson": 29,
        "topic": "Оптимизация локальной LLM",
        "chunks": chunks,
        "local": local,
        "benchmark_available": result is not None,
        "variant_count": len(result.get("variants") or []) if result else 0,
        "questions": 10,
    }


@app.get("/api/lesson")
async def lesson() -> dict[str, Any]:
    return {
        "lesson": 29,
        "title": "Оптимизация локальной LLM",
        "implemented": True,
        "metric": "верных ответов / RAM / tok/s / TTFT",
    }


@app.get("/api/benchmark")
async def benchmark() -> dict[str, Any]:
    result = _load_result()
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Замеры ещё не готовы: запустите Lesson 29/app/scripts/benchmark.py",
        )
    return result


@app.get("/api/variants")
async def variants() -> dict[str, Any]:
    result = _load_result()
    if result is None:
        return {"variants": []}
    return {"variants": result.get("variants") or []}
