"""API урока 21: индексация документов и поиск по чанкам."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import indexer, storage

STRATEGY = Literal["fixed", "structure"]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        if not storage.index_status()["ready"]:
            await asyncio.to_thread(indexer.build_all)
    except Exception:  # noqa: BLE001
        # Индекс можно пересобрать из UI/API; приложение должно подняться.
        pass
    yield


app = FastAPI(
    title="AI Challenge · Lesson 21 document index",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class BuildRequest(BaseModel):
    fixed_size: int | None = Field(default=None, ge=100, le=10_000)
    overlap: int | None = Field(default=None, ge=0, le=2_000)
    structure_max: int | None = Field(default=None, ge=200, le=10_000)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2_000)
    strategy: STRATEGY = "fixed"
    top_k: int = Field(default=5, ge=1, le=20)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "lesson": 21,
        "topic": "Индексация документов",
        "strategies": list(storage.STRATEGIES),
        "ready": storage.index_status()["ready"],
    }


@app.get("/api/lesson")
async def lesson() -> dict[str, Any]:
    return {
        "lesson": 21,
        "title": "Индексация документов",
        "implemented": True,
        "strategies": ["fixed", "structure"],
        "indexes": [str(storage.db_path(s)) for s in storage.STRATEGIES],
    }


@app.get("/api/corpus")
async def corpus() -> dict[str, Any]:
    return indexer.status()["corpus"]


@app.get("/api/index/status")
async def index_status() -> dict[str, Any]:
    return indexer.status()


@app.post("/api/index/build")
async def index_build(payload: BuildRequest | None = None) -> dict[str, Any]:
    payload = payload or BuildRequest()
    try:
        return await asyncio.to_thread(
            indexer.build_all,
            payload.fixed_size,
            payload.overlap,
            payload.structure_max,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/comparison")
async def comparison() -> dict[str, Any]:
    return indexer.comparison()


@app.get("/api/chunks")
async def chunks(
    strategy: STRATEGY = "fixed",
    limit: int = Query(default=50, ge=1, le=5000),
) -> dict[str, Any]:
    rows = storage.read_chunks(strategy, limit)
    summary = storage.read_summary(strategy)
    return {
        "ok": True,
        "strategy": strategy,
        "count": len(rows),
        "total": (summary or {}).get("chunks", len(rows)),
        "chunks": rows,
    }


@app.post("/api/search")
async def search(payload: SearchRequest) -> dict[str, Any]:
    try:
        return {"ok": True, **indexer.search(payload.query, payload.strategy, payload.top_k)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
