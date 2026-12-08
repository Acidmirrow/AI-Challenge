"""Фоновые потоковые задания урока 27.

UI не должен блокировать Streamlit на всё время генерации: API запускает
задание, а фронт опрашивает его состояние и может нажать «Остановить».
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .local_llm import LocalLLM, LocalLLMError
from .manager import GenerationManager

#: Если UI перестал опрашивать задание, считаем, что вкладку закрыли.
STALE_AFTER_S = 15.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Job:
    session_id: str
    request_id: str
    prompt: str
    max_tokens: int
    temperature: float
    status: str = "running"
    stage: str = "Запрос принят"
    progress: float = 0.0
    text: str = ""
    chunks: int = 0
    stats: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    cancel_requested: bool = False
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    last_seen_monotonic: float = field(default_factory=time.monotonic)

    def public(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "request_id": self.request_id,
            "prompt": self.prompt,
            "status": self.status,
            "stage": self.stage,
            "progress": round(self.progress, 4),
            "text": self.text,
            "chunks": self.chunks,
            "stats": self.stats,
            "error": self.error,
            "cancel_requested": self.cancel_requested,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class JobManager:
    def __init__(self, llm: LocalLLM, manager: GenerationManager) -> None:
        self.llm = llm
        self.manager = manager
        self._jobs: dict[str, Job] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    async def start(
        self,
        session_id: str,
        prompt: str,
        *,
        max_tokens: int,
        temperature: float,
        simulate_failure_after: int = 0,
    ) -> Job:
        active = self.manager.begin(session_id)
        job = Job(
            session_id=session_id,
            request_id=active.request_id,
            prompt=prompt,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        self._jobs[session_id] = job
        self._tasks[session_id] = asyncio.create_task(
            self._run(job, active, simulate_failure_after)
        )
        return job

    def poll(self, session_id: str) -> Job | None:
        job = self._jobs.get(session_id)
        if job is None:
            return None
        job.last_seen_monotonic = time.monotonic()
        return job

    def get(self, session_id: str) -> Job | None:
        return self._jobs.get(session_id)

    def cancel(self, session_id: str) -> Job | None:
        job = self._jobs.get(session_id)
        if job is None:
            return None
        job.cancel_requested = True
        self.manager.cancel(session_id)
        return job

    async def _run(self, job: Job, active, simulate_failure_after: int) -> None:
        try:
            async for item in self.llm.stream_chat(
                job.prompt,
                max_tokens=job.max_tokens,
                temperature=job.temperature,
                failure_after_chunks=simulate_failure_after,
            ):
                if job.cancel_requested:
                    job.status = "cancelled"
                    job.stage = "Остановлено пользователем"
                    job.updated_at = _now()
                    return
                if time.monotonic() - job.last_seen_monotonic > STALE_AFTER_S:
                    job.cancel_requested = True
                    job.status = "cancelled"
                    job.stage = "Клиент закрылся, генерация остановлена"
                    job.updated_at = _now()
                    return
                event = str(item.get("event") or "event")
                data = item.get("data") or {}
                job.updated_at = _now()
                if event == "model_load.start":
                    job.stage = "Загрузка модели в память"
                    job.progress = 0.0
                elif event == "model_load.progress":
                    job.stage = "Загрузка модели в память"
                    job.progress = float(data.get("progress") or 0)
                elif event == "model_load.end":
                    job.stage = "Модель загружена"
                    job.progress = 1.0
                elif event == "prompt_processing.start":
                    job.stage = "Обработка промпта"
                    job.progress = 0.0
                elif event == "prompt_processing.progress":
                    job.stage = "Обработка промпта"
                    job.progress = float(data.get("progress") or 0)
                elif event == "message.delta":
                    job.text += str(data.get("content") or "")
                    job.chunks += 1
                    job.stage = "Генерация ответа"
                elif event == "error":
                    job.status = "error"
                    job.error = str(data.get("message") or "ошибка генерации")
                    job.stage = "Ошибка"
                    return
                elif event == "chat.end":
                    result = data.get("result") or {}
                    job.stats = (result or {}).get("stats") or {}
                    job.stage = "Готово"
                    job.status = "done"
            if job.status == "running":
                job.status = "done"
                job.stage = "Готово"
        except asyncio.CancelledError:
            job.status = "cancelled"
            job.stage = "Остановлено"
            raise
        except LocalLLMError as exc:
            job.status = "error"
            job.error = str(exc)
            job.stage = "Ошибка"
        except Exception as exc:  # noqa: BLE001
            job.status = "error"
            job.error = f"Неожиданная ошибка: {exc}"
            job.stage = "Ошибка"
        finally:
            job.updated_at = _now()
            self.manager.finish(active)
            self._tasks.pop(job.session_id, None)
