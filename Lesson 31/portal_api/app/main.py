"""HTTP-интерфейс локального пульта пайплайнов урока 31."""

from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .pipeline import BusyError, PipelineManager
from .settings import Settings

settings = Settings.load()
manager = PipelineManager(settings)

app = FastAPI(title="AI Challenge · Lesson 31 Pipeline", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8500", "http://127.0.0.1:8500"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RunRequest(BaseModel):
    action: Literal["sync", "deploy", "rebuild"]
    confirm: bool = False


@app.get("/api/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "service": "personal-notion-pipeline",
        "dry_run": settings.dry_run,
    }


@app.get("/api/status")
async def status() -> dict[str, object]:
    return manager.status()


@app.post("/api/pipeline/run")
async def run_pipeline(payload: RunRequest) -> dict[str, object]:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Нужно подтвердить запуск пайплайна")
    try:
        return manager.start(payload.action)
    except BusyError as exc:
        raise HTTPException(status_code=409, detail="Другой пайплайн уже выполняется") from exc


@app.get("/api/pipeline/jobs/{job_id}")
async def job(job_id: str) -> dict[str, object]:
    current = manager.get(job_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return current
