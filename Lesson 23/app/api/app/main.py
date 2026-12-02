"""API урока 23: реранкинг, фильтрация, BM25 и переформулировка запроса."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator

from .llm import LLMClient, LLMError
from .questions import all_questions, question_by_id
from .rag import ask_question, evaluate_all
from .retrieval import (
    DEFAULT_CANDIDATE_K,
    DEFAULT_THRESHOLD,
    DEFAULT_TOP_K,
    get_bundle,
    reset_bundle,
)
from .settings import Settings

settings = Settings.load()
llm = LLMClient(settings)
VariantId = Literal["vector", "vector_filter", "hybrid", "rewrite", "fixed"]


def _ready_bundle():
    try:
        return get_bundle()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail=f"Индекс не собран: {exc}",
        ) from exc


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        await asyncio.to_thread(get_bundle)
    except Exception:  # noqa: BLE001
        # Индекс можно пересобрать из UI; API должен подняться.
        pass
    yield
    await llm.close()


app = FastAPI(title="AI Challenge · Lesson 23 Rerank", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RetrievalParams(BaseModel):
    candidate_k: int = Field(default=DEFAULT_CANDIDATE_K, ge=1, le=30)
    top_k: int = Field(default=DEFAULT_TOP_K, ge=1, le=12)
    threshold: float = Field(default=DEFAULT_THRESHOLD, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _candidate_k_must_cover_top_k(self) -> "RetrievalParams":
        if self.candidate_k < self.top_k:
            raise ValueError("candidate_k должен быть больше или равен top_k")
        return self


class AskRequest(RetrievalParams):
    question: str | None = Field(default=None, max_length=2_000)
    question_id: int | None = Field(default=None, ge=1, le=10)
    variant: VariantId = "hybrid"


class SearchRequest(RetrievalParams):
    question: str = Field(min_length=1, max_length=2_000)
    variant: VariantId = "hybrid"


class EvaluateRequest(RetrievalParams):
    pass


@app.get("/api/health")
async def health() -> dict[str, Any]:
    bundle = _ready_bundle()
    return {
        "status": "ok",
        "lesson": 23,
        "topic": "Реранкинг и фильтрация",
        "questions": len(all_questions()),
        "chunks": {
            "fixed": len(bundle.fixed.chunks),
            "structure": len(bundle.structure.chunks),
        },
        "provider": settings.public(),
    }


@app.get("/api/lesson")
async def lesson() -> dict[str, Any]:
    return {
        "lesson": 23,
        "title": "Реранкинг и фильтрация",
        "implemented": True,
        "variants": ["vector", "vector_filter", "hybrid", "rewrite", "fixed"],
        "questions": len(all_questions()),
    }


@app.get("/api/questions")
async def questions() -> dict[str, Any]:
    return {"ok": True, "questions": all_questions()}


@app.get("/api/index/status")
async def index_status() -> dict[str, Any]:
    bundle = _ready_bundle()
    return {
        "ok": True,
        "index": bundle.status(),
        "provider": settings.public(),
    }


@app.post("/api/index/build")
async def index_build() -> dict[str, Any]:
    reset_bundle()
    try:
        bundle = await asyncio.to_thread(get_bundle)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"ok": True, "index": bundle.status(), "provider": settings.public()}


@app.post("/api/search")
async def search(payload: SearchRequest) -> dict[str, Any]:
    if payload.variant == "rewrite":
        raise HTTPException(
            status_code=400,
            detail="Переформулировка требует LLM; используйте /api/ask.",
        )
    bundle = _ready_bundle()
    try:
        result = bundle.search_variant(
            payload.question,
            payload.variant,
            candidate_k=payload.candidate_k,
            top_k=payload.top_k,
            threshold=payload.threshold,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "question": payload.question, **result}


@app.post("/api/ask")
async def ask(payload: AskRequest) -> dict[str, Any]:
    custom_question = (payload.question or "").strip()
    control = question_by_id(payload.question_id) if payload.question_id and not custom_question else None
    question = custom_question or (control.question if control else "")
    if not question:
        raise HTTPException(status_code=400, detail="Нужен текст вопроса или question_id.")
    try:
        result = await ask_question(
            _ready_bundle(),
            llm,
            question,
            variant_id=payload.variant,
            candidate_k=payload.candidate_k,
            top_k=payload.top_k,
            threshold=payload.threshold,
            control=control,
        )
    except LLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    result["provider"] = settings.public()
    return result


@app.post("/api/evaluate")
async def evaluate(payload: EvaluateRequest) -> dict[str, Any]:
    try:
        result = await evaluate_all(
            _ready_bundle(),
            llm,
            candidate_k=payload.candidate_k,
            top_k=payload.top_k,
            threshold=payload.threshold,
        )
    except LLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    result["provider"] = settings.public()
    return result
