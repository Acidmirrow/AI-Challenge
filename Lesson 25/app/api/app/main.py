"""API урока 25: мини-чат с RAG, историей и памятью задачи."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator

from .chat import ChatService
from .llm import LLMClient, LLMError
from .retrieval import (
    DEFAULT_CANDIDATE_K,
    DEFAULT_THRESHOLD,
    DEFAULT_TOP_K,
    VARIANT_BY_ID,
    get_bundle,
    reset_bundle,
)
from .scenarios import SCENARIOS
from .settings import Settings
from .store import ChatStore

settings = Settings.load()
llm = LLMClient(settings)
store = ChatStore(settings.db_path)


def _ready_bundle():
    try:
        return get_bundle()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"Индекс не собран: {exc}") from exc


def _service() -> ChatService:
    return ChatService(_ready_bundle(), llm, store)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        await asyncio.to_thread(get_bundle)
    except Exception:  # noqa: BLE001
        pass
    yield
    await llm.close()


app = FastAPI(
    title="AI Challenge · Lesson 25 RAG Chat Memory",
    version="1.0.0",
    lifespan=lifespan,
)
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


class CreateSessionRequest(BaseModel):
    title: str = Field(default="Новый диалог", max_length=180)
    goal: str = Field(default="", max_length=1_000)
    constraints: str = Field(default="", max_length=1_000)


class ChatRequest(RetrievalParams):
    session_id: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=4_000)


class SearchRequest(RetrievalParams):
    question: str = Field(min_length=1, max_length=4_000)


class RunScenariosRequest(RetrievalParams):
    scenario_id: str | None = Field(default=None, max_length=80)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    bundle = _ready_bundle()
    return {
        "status": "ok",
        "lesson": 25,
        "topic": "Мини-чат с RAG и памятью",
        "scenarios": len(SCENARIOS),
        "sessions": store.count_sessions(),
        "messages_per_scenario": [len(item.turns) for item in SCENARIOS],
        "chunks": {
            "fixed": len(bundle.fixed.chunks),
            "structure": len(bundle.structure.chunks),
        },
        "provider": settings.public(),
    }


@app.get("/api/lesson")
async def lesson() -> dict[str, Any]:
    return {
        "lesson": 25,
        "title": "Мини-чат с RAG и памятью",
        "implemented": True,
        "scenarios": len(SCENARIOS),
        "scenario_messages": 15,
        "incomplete_per_scenario": 5,
    }


@app.get("/api/scenarios")
async def scenarios() -> dict[str, Any]:
    return {"ok": True, "scenarios": [item.public() for item in SCENARIOS]}


@app.get("/api/index/status")
async def index_status() -> dict[str, Any]:
    bundle = _ready_bundle()
    return {
        "ok": True,
        "index": bundle.status(),
        "provider": settings.public(),
        "memory": {"sessions": store.count_sessions()},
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
    found = _ready_bundle().structure.search_variant(
        payload.question,
        VARIANT_BY_ID["hybrid"],
        candidate_k=payload.candidate_k,
        top_k=payload.top_k,
        threshold=payload.threshold,
    )
    return {"ok": True, "question": payload.question, **found}


@app.post("/api/sessions")
async def create_session(payload: CreateSessionRequest) -> dict[str, Any]:
    item = _service().create_session(
        title=payload.title, goal=payload.goal, constraints=payload.constraints
    )
    return {"ok": True, "session": item}


@app.get("/api/sessions")
async def list_sessions() -> dict[str, Any]:
    return {"ok": True, "sessions": store.list_sessions()}


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str) -> dict[str, Any]:
    item = store.get_session(session_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Сессия не найдена")
    return {"ok": True, "session": item, "messages": store.messages(session_id)}


@app.post("/api/chat")
async def chat(payload: ChatRequest) -> dict[str, Any]:
    try:
        result = await _service().chat_turn(
            payload.session_id,
            payload.message,
            candidate_k=payload.candidate_k,
            top_k=payload.top_k,
            threshold=payload.threshold,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    result["provider"] = settings.public()
    return result


@app.post("/api/scenarios/run")
async def run_scenarios(payload: RunScenariosRequest) -> dict[str, Any]:
    try:
        service = _service()
        if payload.scenario_id:
            result: dict[str, Any] = await service.run_scenario(payload.scenario_id)
        else:
            result = await service.run_all_scenarios()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    result["provider"] = settings.public()
    return result
