"""API урока 28: полностью локальный RAG и сравнение с облаком."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator

from .evaluation import STRATEGIES, STRATEGY_LABELS, evaluate_backend
from .llm import LLMClient
from .local_completer import LocalCompleter
from .questions import all_questions
from .retrieval import (
    DEFAULT_CANDIDATE_K,
    DEFAULT_THRESHOLD,
    DEFAULT_TOP_K,
    get_bundle,
    reset_bundle,
)
from .settings import Settings

settings = Settings.load()
cloud = LLMClient(settings)
local = LocalCompleter(settings)
DATA_DIR = Path(os.getenv("LESSON28_DATA_DIR", "/srv/data"))
RESULT_PATH = DATA_DIR / "lesson28_eval.json"
EVAL_JOBS: dict[str, dict[str, Any]] = {}
EVAL_TASKS: dict[str, asyncio.Task[None]] = {}
EVAL_ACTIVE: str | None = None


def _bundle():
    try:
        return get_bundle()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"Индекс не собран: {exc}") from exc


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        await asyncio.to_thread(get_bundle)
    except Exception:  # noqa: BLE001
        pass
    yield
    await cloud.close()
    await local.close()


app = FastAPI(
    title="AI Challenge · Lesson 28 Local RAG",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class EvaluateRequest(BaseModel):
    backend: Literal["local", "cloud", "compare"] = "compare"
    strategies: list[Literal["full", "compact", "fewer"]] = [
        "full",
        "compact",
        "fewer",
    ]
    candidate_k: int = Field(default=DEFAULT_CANDIDATE_K, ge=1, le=30)
    top_k: int = Field(default=DEFAULT_TOP_K, ge=1, le=8)
    threshold: float = Field(default=DEFAULT_THRESHOLD, ge=0.0, le=1.0)
    context_limit: int = Field(default=8192, ge=1024, le=131072)
    save: bool = True
    reuse_local: bool = False

    @model_validator(mode="after")
    def _validate(self) -> "EvaluateRequest":
        if self.candidate_k < self.top_k:
            raise ValueError("candidate_k должен быть больше или равен top_k")
        if not self.strategies:
            raise ValueError("нужна хотя бы одна стратегия")
        return self


def _job_public(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "job_id": job["job_id"],
        "status": job["status"],
        "stage": job["stage"],
        "completed": job["completed"],
        "total": job["total"],
        "percent": round(100 * job["completed"] / job["total"], 1)
        if job["total"]
        else 0,
        "result": job.get("result") if job["status"] != "running" else None,
        "error": job.get("error"),
        "save_error": job.get("save_error"),
    }


def _write_result(result: dict[str, Any]) -> str | None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        RESULT_PATH.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError as exc:
        return f"Результат не сохранён: {exc}"
    return None


def _saved_local_runs() -> list[dict[str, Any]]:
    """Вернуть сохранённые локальные прогоны для сравнения без пересчёта."""
    if not RESULT_PATH.is_file():
        return []
    try:
        payload = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    runs = payload.get("local_runs") if isinstance(payload, dict) else None
    if not isinstance(runs, list):
        return []
    return [run for run in runs if isinstance(run, dict)]


def _local_runs_to_reuse(payload: EvaluateRequest) -> list[dict[str, Any]]:
    if payload.backend != "compare" or not payload.reuse_local:
        return []
    saved = _saved_local_runs()
    if len(saved) < len(payload.strategies):
        return []
    wanted = {run.get("summary", {}).get("strategy") for run in saved}
    if not set(payload.strategies).issubset(wanted):
        return []
    return [run for run in saved if run.get("summary", {}).get("strategy") in payload.strategies]


async def _run_eval_job(job: dict[str, Any], payload: EvaluateRequest) -> None:
    global EVAL_ACTIVE
    local_runs: list[dict[str, Any]] = []
    cloud_run: dict[str, Any] | None = None
    reuse = _local_runs_to_reuse(payload)
    try:
        bundle = _bundle()
        base = 0
        if reuse:
            local_runs = reuse
            job["stage"] = "Использую сохранённые локальные результаты"
        elif payload.backend in ("local", "compare"):
            for strategy in payload.strategies:
                label = STRATEGY_LABELS[strategy]
                start_at = base

                def local_progress(
                    done: int,
                    total: int,
                    *,
                    label: str = label,
                    start_at: int = start_at,
                ) -> None:
                    job["completed"] = start_at + done
                    job["stage"] = f"Локальная · {label} · вопрос {done}/{total}"

                local_runs.append(
                    await evaluate_backend(
                        bundle,
                        local,
                        "local",
                        strategy=strategy,
                        candidate_k=payload.candidate_k,
                        top_k=payload.top_k,
                        threshold=payload.threshold,
                        context_limit=payload.context_limit,
                        progress=local_progress,
                    )
                )
                base += 15
        if payload.backend in ("cloud", "compare"):
            if not settings.configured:
                raise RuntimeError("Облачный baseline не настроен: нет ключа провайдера.")
            start_at = base
            job["stage"] = "Облачная модель · полный top-5"

            def cloud_progress(done: int, total: int) -> None:
                job["completed"] = start_at + done
                job["stage"] = f"Облачная модель · вопрос {done}/{total}"

            cloud_run = await evaluate_backend(
                bundle,
                cloud,
                "cloud",
                strategy="full",
                candidate_k=payload.candidate_k,
                top_k=payload.top_k,
                threshold=payload.threshold,
                context_limit=131072,
                progress=cloud_progress,
            )
        result = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "local_runs": local_runs,
            "cloud_run": cloud_run,
            "settings": {
                "candidate_k": payload.candidate_k,
                "top_k": payload.top_k,
                "threshold": payload.threshold,
                "context_limit": payload.context_limit,
                "local": settings.local_public(),
                "cloud": settings.public(),
            },
        }
        if payload.save:
            save_error = _write_result(result)
            if save_error:
                job["save_error"] = save_error
        job["result"] = result
        job["status"] = "done"
        job["stage"] = "Готово"
        job["completed"] = job["total"]
    except asyncio.CancelledError:
        job["status"] = "cancelled"
        job["stage"] = "Остановлено"
        raise
    except Exception as exc:  # noqa: BLE001
        job["status"] = "error"
        job["error"] = str(exc)
        job["stage"] = "Ошибка"
    finally:
        EVAL_ACTIVE = None
        EVAL_TASKS.pop(job["job_id"], None)


@app.post("/api/evaluate/jobs")
async def start_evaluate_job(payload: EvaluateRequest) -> dict[str, Any]:
    global EVAL_ACTIVE
    if EVAL_ACTIVE and EVAL_JOBS.get(EVAL_ACTIVE, {}).get("status") == "running":
        raise HTTPException(
            status_code=409,
            detail="Другой прогон уже выполняется. Дождитесь завершения.",
        )
    local_count = (
        0
        if _local_runs_to_reuse(payload)
        else len(payload.strategies)
        if payload.backend in ("local", "compare")
        else 0
    )
    cloud_count = 1 if payload.backend in ("cloud", "compare") else 0
    total = (local_count + cloud_count) * 15
    job_id = uuid.uuid4().hex[:12]
    job = {
        "job_id": job_id,
        "status": "running",
        "stage": (
            "Использую сохранённые локальные результаты"
            if payload.backend == "compare" and _local_runs_to_reuse(payload)
            else "Подготовка индекса"
        ),
        "completed": 0,
        "total": total,
    }
    EVAL_JOBS[job_id] = job
    EVAL_ACTIVE = job_id
    EVAL_TASKS[job_id] = asyncio.create_task(_run_eval_job(job, payload))
    return {"ok": True, "job": _job_public(job)}


@app.get("/api/evaluate/jobs/{job_id}")
async def get_evaluate_job(job_id: str) -> dict[str, Any]:
    job = EVAL_JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return {"ok": True, "job": _job_public(job)}


@app.get("/api/health")
async def health() -> dict[str, Any]:
    bundle = _bundle()
    local_status = await local.status()
    return {
        "status": "ok",
        "lesson": 28,
        "topic": "Локальная LLM + RAG",
        "chunks": {
            "fixed": len(bundle.fixed.chunks),
            "structure": len(bundle.structure.chunks),
        },
        "questions": len(all_questions()),
        "local": local_status,
        "cloud": settings.public(),
        "context_limit": settings.local_context_length,
        "strategies": [
            {"id": item, "label": STRATEGY_LABELS[item]} for item in STRATEGIES
        ],
        "results_saved": RESULT_PATH.is_file(),
    }


@app.get("/api/lesson")
async def lesson() -> dict[str, Any]:
    return {
        "lesson": 28,
        "title": "Локальная LLM + RAG",
        "implemented": True,
        "result": "локальный retrieval + локальная генерация, сравнение с облаком",
    }


@app.get("/api/questions")
async def questions() -> dict[str, Any]:
    return {"questions": all_questions()}


@app.get("/api/results")
async def results() -> dict[str, Any]:
    if not RESULT_PATH.is_file():
        return {"available": False, "runs": []}
    return {
        "available": True,
        "payload": json.loads(RESULT_PATH.read_text(encoding="utf-8")),
    }


@app.post("/api/evaluate")
async def evaluate(payload: EvaluateRequest) -> dict[str, Any]:
    bundle = _bundle()
    local_runs: list[dict[str, Any]] = []
    cloud_run: dict[str, Any] | None = None
    if payload.backend in ("local", "compare"):
        for strategy in payload.strategies:
            local_runs.append(
                await evaluate_backend(
                    bundle,
                    local,
                    "local",
                    strategy=strategy,
                    candidate_k=payload.candidate_k,
                    top_k=payload.top_k,
                    threshold=payload.threshold,
                    context_limit=payload.context_limit,
                )
            )
    if payload.backend in ("cloud", "compare"):
        if not settings.configured:
            raise HTTPException(
                status_code=503,
                detail="Облачный baseline не настроен: нет ключа провайдера.",
            )
        cloud_run = await evaluate_backend(
            bundle,
            cloud,
            "cloud",
            strategy="full",
            candidate_k=payload.candidate_k,
            top_k=payload.top_k,
            threshold=payload.threshold,
            context_limit=131072,
        )
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "local_runs": local_runs,
        "cloud_run": cloud_run,
        "settings": {
            "candidate_k": payload.candidate_k,
            "top_k": payload.top_k,
            "threshold": payload.threshold,
            "context_limit": payload.context_limit,
            "local": settings.local_public(),
            "cloud": settings.public(),
        },
    }
    if payload.save:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            RESULT_PATH.write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            # Результат уже посчитан; не скрываем его из-за прав на volume.
            result["save_error"] = f"Результат не сохранён: {exc}"
    return result
