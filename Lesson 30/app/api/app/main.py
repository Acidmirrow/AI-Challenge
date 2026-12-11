"""API урока 30: гибрид локальной и облачной моделей."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .cloud import CloudClient
from .local import LocalClient
from .router import SCENARIOS, run_hybrid
from .settings import Settings

settings = Settings.load()
local = LocalClient(settings)
cloud = CloudClient(settings)
REPORT_PATH = settings.data_dir / "report30.json"


async def _load_local_status() -> dict[str, Any]:
    status = await local.status()
    return {
        **status,
        "model": settings.local_model,
        "context_length": settings.local_context_length,
    }


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    await local.close()
    await cloud.close()


app = FastAPI(title="AI Challenge · Lesson 30 Hybrid Router", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RunRequest(BaseModel):
    offline: bool = False
    limit: int | None = Field(default=None, ge=1, le=20)


def _read_report() -> dict[str, Any] | None:
    if not REPORT_PATH.is_file():
        return None
    try:
        payload = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


@app.get("/api/health")
async def health() -> dict[str, Any]:
    local_status = await _load_local_status()
    report = _read_report()
    return {
        "status": "ok",
        "lesson": 30,
        "topic": "Гибрид: локально + облако",
        "local": local_status,
        "cloud": settings.public(),
        "mode": "hybrid" if settings.cloud_configured else "local_only",
        "pricing": {"input_usd_per_1m": settings.price_in, "output_usd_per_1m": settings.price_out},
        "scenarios": len(SCENARIOS),
        "report_available": report is not None,
        "report_summary": (report or {}).get("summary"),
    }


@app.get("/api/lesson")
async def lesson() -> dict[str, Any]:
    return {
        "lesson": 30,
        "title": "Гибрид: локально + облако",
        "implemented": True,
        "routing": "local-first with code validation and cloud fallback",
        "cloud_key": "server-side only",
    }


@app.get("/api/scenarios")
async def scenarios() -> dict[str, Any]:
    return {"scenarios": [item.public() for item in SCENARIOS]}


@app.get("/api/report")
async def report() -> dict[str, Any]:
    payload = _read_report()
    if payload is None:
        raise HTTPException(
            status_code=404,
            detail="Отчёта ещё нет: запустите 20 запросов в UI или скрипте.",
        )
    return payload


@app.post("/api/run")
async def run(payload: RunRequest) -> dict[str, Any]:
    result = await run_hybrid(
        local,
        cloud,
        settings,
        offline=payload.offline,
        limit=payload.limit,
    )
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    try:
        REPORT_PATH.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError as exc:
        result["save_error"] = f"Отчёт не сохранён: {exc}"
    return result
