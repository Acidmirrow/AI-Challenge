"""FastAPI урока 27: потоковый чат с локальной моделью."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .local_llm import LocalLLM, LocalLLMError
from .jobs import JobManager
from .manager import GenerationBusy, GenerationManager
from .settings import Settings

settings = Settings.load()
llm = LocalLLM(settings)
manager = GenerationManager()
jobs = JobManager(llm, manager)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    await llm.close()


app = FastAPI(
    title="AI Challenge · Lesson 27 Local LLM Integration",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatStreamRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=80)
    prompt: str = Field(min_length=1, max_length=20_000)
    max_tokens: int = Field(default=512, ge=1, le=2_048)
    temperature: float = Field(default=0.2, ge=0.0, le=1.5)
    #: Скрытый тестовый переключатель для проверки обрыва посреди ответа.
    simulate_failure_after: int = Field(default=0, ge=0, le=10_000)


class CancelRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=80)


class LoadRequest(BaseModel):
    context_length: int | None = Field(default=None, ge=512, le=262_144)


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/health")
async def health() -> dict[str, Any]:
    local = await llm.status()
    return {
        "status": "ok",
        "lesson": 27,
        "topic": "Интеграция локальной LLM в приложение",
        "local": local,
        "generation": {"active": manager.active()},
        "provider": settings.public(),
    }


@app.get("/api/lesson")
async def lesson() -> dict[str, Any]:
    return {
        "lesson": 27,
        "title": "Интеграция локальной LLM в приложение",
        "implemented": True,
        "mode": "streaming",
        "local_only": True,
    }


@app.get("/api/models")
async def models() -> dict[str, Any]:
    try:
        items = await llm.models()
    except LocalLLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    return {"ok": True, "models": items, "selected": llm.selected_model(items)}


@app.post("/api/model/load")
async def load_model(payload: LoadRequest) -> dict[str, Any]:
    try:
        return await llm.load(context_length=payload.context_length)
    except LocalLLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.post("/api/model/unload")
async def unload_model() -> dict[str, Any]:
    try:
        return await llm.unload()
    except LocalLLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.get("/api/generation")
async def generation() -> dict[str, Any]:
    return {"active": manager.active()}


@app.post("/api/chat/cancel")
async def cancel(payload: CancelRequest) -> dict[str, Any]:
    item = manager.cancel(payload.session_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Нет активной генерации")
    return {"ok": True, "cancelled": item.as_dict()}


@app.post("/api/chat/jobs")
async def start_job(payload: ChatStreamRequest) -> Any:
    try:
        job = await jobs.start(
            payload.session_id,
            payload.prompt,
            max_tokens=payload.max_tokens,
            temperature=payload.temperature,
            simulate_failure_after=payload.simulate_failure_after,
        )
    except GenerationBusy as exc:
        return JSONResponse(
            status_code=409,
            content={
                "detail": str(exc),
                "code": "generation_in_progress",
                "active": exc.active.as_dict(),
            },
        )
    return {"ok": True, "job": job.public()}


@app.get("/api/chat/jobs/{session_id}")
async def get_job(session_id: str) -> dict[str, Any]:
    job = jobs.poll(session_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return {"ok": True, "job": job.public()}


@app.post("/api/chat/jobs/{session_id}/cancel")
async def cancel_job(session_id: str) -> dict[str, Any]:
    job = jobs.cancel(session_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return {"ok": True, "job": job.public()}


async def _stream(
    request: Request,
    payload: ChatStreamRequest,
    active,
) -> AsyncIterator[str]:
    try:
        yield _sse(
            "meta",
            {
                "request_id": active.request_id,
                "session_id": payload.session_id,
                "model": settings.model or "auto",
                "message": "Запрос принят; ждём модель и первые токены…",
            },
        )
        async for item in llm.stream_chat(
            payload.prompt,
            max_tokens=payload.max_tokens,
            temperature=payload.temperature,
            failure_after_chunks=payload.simulate_failure_after,
        ):
            if await request.is_disconnected():
                active.cancelled = True
                return
            if active.cancelled:
                yield _sse("cancelled", {"request_id": active.request_id})
                return
            event = str(item.get("event") or "event")
            data = item.get("data") or {}
            if event == "message.delta":
                active.chunks += 1
            if event == "error":
                yield _sse("error", {"request_id": active.request_id, **data})
                return
            yield _sse(event, data)
            if event == "chat.end":
                yield _sse(
                    "done",
                    {
                        "request_id": active.request_id,
                        "chunks": active.chunks,
                    },
                )
                return
    except asyncio.CancelledError:
        active.cancelled = True
        raise
    except LocalLLMError as exc:
        yield _sse(
            "error",
            {
                "request_id": active.request_id,
                "message": str(exc),
                "status": exc.status,
            },
        )
    except Exception as exc:  # noqa: BLE001
        yield _sse(
            "error",
            {
                "request_id": active.request_id,
                "message": f"Неожиданная ошибка генерации: {exc}",
                "status": 500,
            },
        )
    finally:
        manager.finish(active)


@app.post("/api/chat/stream")
async def chat_stream(payload: ChatStreamRequest, request: Request):
    try:
        active = manager.begin(payload.session_id)
    except GenerationBusy as exc:
        return JSONResponse(
            status_code=409,
            content={
                "detail": str(exc),
                "code": "generation_in_progress",
                "active": exc.active.as_dict(),
            },
        )
    return StreamingResponse(
        _stream(request, payload, active),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/chat")
async def chat(payload: ChatStreamRequest) -> dict[str, Any]:
    try:
        return await llm.chat(
            payload.prompt,
            max_tokens=payload.max_tokens,
            temperature=payload.temperature,
        )
    except LocalLLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
