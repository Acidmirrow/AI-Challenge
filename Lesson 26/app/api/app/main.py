"""API урока 26: локальная LLM и бюджет железа."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .benchmark import PROMPTS, read_measurements, run_full, run_three
from .local_llm import LocalLLM, LocalLLMError
from .settings import Settings

settings = Settings.load()
llm = LocalLLM(settings)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    await llm.close()


app = FastAPI(
    title="AI Challenge · Lesson 26 Local LLM",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=20_000)
    max_tokens: int = Field(default=1024, ge=1, le=4_096)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    local = await llm.status()
    measurements = read_measurements(settings.measurements_path)
    return {
        "status": "ok",
        "lesson": 26,
        "topic": "Запуск локальной LLM и бюджет железа",
        "local": local,
        "provider": settings.public(),
        "measurements_available": measurements.get("available", False),
    }


@app.get("/api/lesson")
async def lesson() -> dict[str, Any]:
    return {
        "lesson": 26,
        "title": "Запуск локальной LLM и бюджет железа",
        "implemented": True,
        "prompts": len(PROMPTS),
        "local_only": True,
    }


@app.get("/api/models")
async def models() -> dict[str, Any]:
    try:
        items = await llm.models()
    except LocalLLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    return {
        "ok": True,
        "models": items,
        "selected": llm.selected_model(items),
    }


@app.get("/api/prompts")
async def prompts() -> dict[str, Any]:
    return {"ok": True, "prompts": PROMPTS}


@app.get("/api/measurements")
async def measurements() -> dict[str, Any]:
    return read_measurements(settings.measurements_path)


@app.post("/api/chat")
async def chat(payload: ChatRequest) -> dict[str, Any]:
    try:
        result = await llm.chat(
            payload.prompt,
            max_tokens=payload.max_tokens,
            temperature=payload.temperature,
        )
    except LocalLLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    return result


@app.post("/api/benchmark")
async def benchmark() -> dict[str, Any]:
    try:
        return await run_full(llm)
    except LocalLLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@app.post("/api/benchmark/three")
async def benchmark_three() -> dict[str, Any]:
    try:
        return {"three_prompts": await run_three(llm)}
    except LocalLLMError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
