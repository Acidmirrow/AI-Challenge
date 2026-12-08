"""Проверки фонового job-менеджера урока 27."""

from __future__ import annotations

import asyncio

import pytest

from app.jobs import JobManager
from app.manager import GenerationBusy, GenerationManager


class FakeStreamingLLM:
    async def stream_chat(self, prompt: str, **_: object):
        yield {"event": "model_load.start", "data": {}}
        yield {"event": "model_load.progress", "data": {"progress": 0.5}}
        yield {"event": "model_load.end", "data": {"load_time_seconds": 1.2}}
        yield {"event": "message.delta", "data": {"content": "При"}}
        yield {"event": "message.delta", "data": {"content": "вет"}}
        yield {
            "event": "chat.end",
            "data": {
                "result": {
                    "stats": {
                        "total_output_tokens": 2,
                        "tokens_per_second": 10.0,
                    }
                }
            },
        }


@pytest.mark.asyncio
async def test_job_accumulates_text_and_finishes() -> None:
    manager = GenerationManager()
    jobs = JobManager(FakeStreamingLLM(), manager)  # type: ignore[arg-type]
    job = await jobs.start("s1", "привет", max_tokens=16, temperature=0.2)
    assert job.status == "running"
    await asyncio.sleep(0)
    polled = jobs.poll("s1")
    assert polled is not None
    assert polled.text == "Привет"
    assert polled.status == "done"
    assert polled.stats["total_output_tokens"] == 2
    assert manager.get("s1") is None


@pytest.mark.asyncio
async def test_job_rejects_second_start() -> None:
    manager = GenerationManager()
    jobs = JobManager(FakeStreamingLLM(), manager)  # type: ignore[arg-type]
    await jobs.start("s1", "первый", max_tokens=16, temperature=0.2)
    with pytest.raises(GenerationBusy):
        await jobs.start("s1", "второй", max_tokens=16, temperature=0.2)
    jobs.cancel("s1")
    await asyncio.sleep(0.05)
