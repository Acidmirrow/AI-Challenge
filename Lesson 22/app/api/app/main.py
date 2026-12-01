"""API урока 22: RAG-ответы и разбор ошибок на 10 контрольных вопросах."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .llm import LLMClient, LLMError
from .questions import all_questions, question_by_id
from .rag import ask_question, evaluate_all
from .retrieval import get_index, reset_index
from .settings import Settings

settings = Settings.load()
llm = LLMClient(settings)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        await asyncio.to_thread(get_index)
    except Exception:  # noqa: BLE001
        # Индекс можно пересобрать из UI; API должен подняться.
        pass
    yield
    await llm.close()


app = FastAPI(title="AI Challenge · Lesson 22 RAG", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class AskRequest(BaseModel):
    question: str | None = Field(default=None, max_length=2_000)
    question_id: int | None = Field(default=None, ge=1, le=10)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["both", "rag", "no_rag"] = "both"


class EvaluateRequest(BaseModel):
    top_k: int = Field(default=5, ge=1, le=20)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    index = get_index()
    return {
        "status": "ok",
        "lesson": 22,
        "topic": "Первый RAG-запрос",
        "questions": len(all_questions()),
        "chunks": len(index.chunks),
        "provider": settings.public(),
    }


@app.get("/api/lesson")
async def lesson() -> dict[str, Any]:
    return {
        "lesson": 22,
        "title": "Первый RAG-запрос",
        "implemented": True,
        "modes": ["rag", "no_rag"],
        "questions": len(all_questions()),
    }


@app.get("/api/questions")
async def questions() -> dict[str, Any]:
    return {"ok": True, "questions": all_questions()}


@app.get("/api/index/status")
async def index_status() -> dict[str, Any]:
    index = get_index()
    return {
        "ok": True,
        "index": index.status(),
        "provider": settings.public(),
    }


@app.post("/api/index/build")
async def index_build() -> dict[str, Any]:
    reset_index()
    try:
        index = await asyncio.to_thread(get_index)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"ok": True, "index": index.status(), "provider": settings.public()}


@app.post("/api/search")
async def search(payload: AskRequest) -> dict[str, Any]:
    if not payload.question:
        raise HTTPException(status_code=400, detail="Нужен текст вопроса.")
    index = get_index()
    return {
        "ok": True,
        "question": payload.question,
        "top_k": payload.top_k,
        "results": index.search(payload.question, payload.top_k),
    }


@app.post("/api/ask")
async def ask(payload: AskRequest) -> dict[str, Any]:
    control = question_by_id(payload.question_id) if payload.question_id else None
    question = (payload.question or (control.question if control else "")).strip()
    if not question:
        raise HTTPException(status_code=400, detail="Нужен текст вопроса или question_id.")
    try:
        result = await ask_question(
            get_index(),
            llm,
            question,
            top_k=payload.top_k,
            mode=payload.mode,
            control=control,
        )
    except LLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    result["provider"] = settings.public()
    return result


@app.post("/api/evaluate")
async def evaluate(payload: EvaluateRequest) -> dict[str, Any]:
    try:
        result = await evaluate_all(get_index(), llm, top_k=payload.top_k)
    except LLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    result["provider"] = settings.public()
    return result
