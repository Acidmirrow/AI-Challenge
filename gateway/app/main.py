"""Единая точка входа в API всех уроков.

Один хост и один порт для всего курса: `/lesson-01/api/...` уходит в API урока 01,
`/lesson-02/api/...` — в API урока 02 и так далее. Код каждого урока при этом живёт
в своей папке (`Lesson 0X/app/api`) и не смешивается с остальными — шлюз только
проксирует запросы, включая потоковые (SSE) ответы чата.
"""

from __future__ import annotations

import logging
import os

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("ai-challenge.gateway")


def _upstreams() -> dict[str, str]:
    """Адреса API уроков внутри compose-сети."""
    default = {
        "lesson-01": "http://lesson-01-api:8000",
        "lesson-02": "http://lesson-02-api:8000",
        "lesson-03": "http://lesson-03-api:8000",
        "lesson-04": "http://lesson-04-api:8000",
        "lesson-05": "http://lesson-05-api:8000",
        "lesson-06": "http://lesson-06-api:8000",
        "lesson-07": "http://lesson-07-api:8000",
        "lesson-08": "http://lesson-08-api:8000",
        "lesson-09": "http://lesson-09-api:8000",
        "lesson-10": "http://lesson-10-api:8000",
        "lesson-11": "http://lesson-11-api:8000",
        "lesson-12": "http://lesson-12-api:8000",
        "lesson-13": "http://lesson-13-api:8000",
        "lesson-14": "http://lesson-14-api:8000",
        "lesson-15": "http://lesson-15-api:8000",
        "lesson-16": "http://lesson-16-api:8000",
        "lesson-17": "http://lesson-17-api:8000",
        "lesson-18": "http://lesson-18-api:8000",
        "lesson-19": "http://lesson-19-api:8000",
        "lesson-20": "http://lesson-20-api:8000",
        "lesson-21": "http://lesson-21-api:8000",
        "lesson-22": "http://lesson-22-api:8000",
        "lesson-23": "http://lesson-23-api:8000",
        "lesson-24": "http://lesson-24-api:8000",
        "lesson-25": "http://lesson-25-api:8000",
        "lesson-26": "http://lesson-26-api:8000",
        "lesson-27": "http://lesson-27-api:8000",
        "lesson-28": "http://lesson-28-api:8000",
        "lesson-29": "http://lesson-29-api:8000",
        "lesson-30": "http://lesson-30-api:8000",
        "lesson-31": "http://host.docker.internal:8131",
    }
    for lesson, value in default.items():
        override = os.getenv(f"{lesson.upper().replace('-', '_')}_URL", "")
        if override:
            default[lesson] = override.rstrip("/")
    return default


UPSTREAMS = _upstreams()

TITLES = {
    "lesson-01": "Урок 01 — чат с моделью",
    "lesson-02": "Урок 02 — форматы ответа",
    "lesson-03": "Урок 03 — способы рассуждений",
    "lesson-04": "Урок 04 — температура",
    "lesson-05": "Урок 05 — сравнение моделей",
    "lesson-06": "Урок 06 — ИИ-агент",
    "lesson-07": "Урок 07 — сохранение контекста",
    "lesson-08": "Урок 08 — работа с токенами",
    "lesson-09": "Урок 09 — управление контекстом: сжатие истории",
    "lesson-10": "Урок 10 — управление контекстом: сравнение стратегий",
    "lesson-11": "Урок 11 — модель памяти ассистента",
    "lesson-12": "Урок 12 — персонализация ассистента",
    "lesson-13": "Урок 13 — состояние задачи (Task state machine)",
    "lesson-14": "Урок 14 — инварианты и ограничения состояния",
    "lesson-15": "Урок 15 — устаревание и конфликты памяти",
    "lesson-16": "Урок 16 — подключение MCP",
    "lesson-17": "Урок 17 — первый инструмент MCP",
    "lesson-18": "Урок 18 — планировщик и фоновые задачи",
    "lesson-19": "Урок 19 — композиция MCP инструментов",
    "lesson-20": "Урок 20 — оркестрация MCP",
    "lesson-21": "Урок 21 — индексация документов",
    "lesson-22": "Урок 22 — первый RAG-запрос",
    "lesson-23": "Урок 23 — реранкинг и фильтрация",
    "lesson-24": "Урок 24 — цитаты и анти-галлюцинации",
    "lesson-25": "Урок 25 — мини-чат с RAG и памятью",
    "lesson-26": "Урок 26 — локальная LLM и бюджет железа",
    "lesson-27": "Урок 27 — интеграция локальной LLM",
    "lesson-28": "Урок 28 — локальная LLM + RAG",
    "lesson-29": "Урок 29 — оптимизация локальной LLM",
    "lesson-30": "Урок 30 — гибрид локально + облако",
    "lesson-31": "Урок 31 — Personal Notion: пайплайн",
}

#: заголовки, которые нельзя пробрасывать как есть
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "transfer-encoding",
    "upgrade",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "host",
    "content-length",
}

app = FastAPI(title="AI Challenge Gateway", version="1.0.0")


@app.get("/api/lessons")
async def lessons() -> list[dict]:
    """Список уроков и адресов, чтобы UI и curl видели одну картину."""
    return [
        {"id": lesson, "title": TITLES.get(lesson, lesson), "base": f"/{lesson}/api"}
        for lesson in UPSTREAMS
    ]


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "lessons": list(UPSTREAMS)}


@app.api_route(
    "/{lesson}/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
)
async def proxy(lesson: str, path: str, request: Request):
    """Проксировать запрос в API нужного урока, сохраняя стриминг ответа."""
    base = UPSTREAMS.get(lesson)
    if base is None:
        return JSONResponse({"detail": f"Неизвестный урок: {lesson}"}, status_code=404)

    url = f"{base}/{path}"
    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in HOP_BY_HOP
    }
    body = await request.body()
    client = httpx.AsyncClient(
        timeout=httpx.Timeout(
            float(os.getenv("GATEWAY_UPSTREAM_TIMEOUT", "1800")), connect=10.0
        )
    )

    try:
        upstream = client.build_request(
            request.method,
            url,
            params=request.query_params,
            headers=headers,
            content=body,
        )
        response = await client.send(upstream, stream=True)
    except httpx.TimeoutException as exc:
        await client.aclose()
        logger.warning("upstream %s: таймаут: %s", url, exc)
        return JSONResponse(
            {
                "detail": (
                    f"API урока {lesson} не ответил за "
                    f"{os.getenv('GATEWAY_UPSTREAM_TIMEOUT', '1800')} с. "
                    "Для длинного прогона повторите запрос или увеличьте "
                    "GATEWAY_UPSTREAM_TIMEOUT."
                ),
                "kind": "gateway_timeout",
            },
            status_code=504,
        )
    except httpx.HTTPError as exc:
        await client.aclose()
        logger.warning("upstream %s недоступен: %s", url, exc)
        return JSONResponse(
            {"detail": f"API урока {lesson} недоступен: {exc}", "kind": "gateway"},
            status_code=502,
        )

    passthrough = {
        key: value
        for key, value in response.headers.items()
        if key.lower() not in HOP_BY_HOP
    }
    media_type = response.headers.get("content-type", "").split(";")[0].strip()

    if media_type == "text/event-stream":
        async def relay():
            try:
                async for chunk in response.aiter_raw():
                    yield chunk
            finally:
                await response.aclose()
                await client.aclose()

        return StreamingResponse(
            relay(),
            status_code=response.status_code,
            headers={**passthrough, "cache-control": "no-cache"},
            media_type="text/event-stream",
        )

    try:
        content = await response.aread()
    finally:
        await response.aclose()
        await client.aclose()

    return Response(
        content=content,
        status_code=response.status_code,
        headers=passthrough,
        media_type=media_type or None,
    )
