"""Вкладка урока 31: локальный пульт синхронизации, деплоя и пересоздания Personal Notion."""

from __future__ import annotations

import os
import time
from typing import Any

import httpx
import streamlit as st

API_BASE = os.getenv("LESSON_31_API_BASE_URL", "http://localhost:8131").rstrip("/")
TIMEOUT = httpx.Timeout(30.0, connect=5.0)

GHOST_CSS = """
[data-stale="true"] {
    opacity: 0 !important;
    visibility: hidden !important;
    pointer-events: none !important;
    transition: none !important;
}
.lesson31-hero {
    border: 1px solid var(--border, #35312d);
    border-radius: 16px;
    padding: 22px 24px;
    background: linear-gradient(135deg, rgba(242,166,90,.09), rgba(255,255,255,0));
    margin-bottom: 16px;
}
.lesson31-hero h2 { margin: 0 0 6px; font-size: 1.55rem; }
.lesson31-hero p { margin: 0; opacity: .78; }
"""


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        with httpx.Client(base_url=API_BASE, timeout=TIMEOUT) as client:
            response = client.request(method, path, **kwargs)
    except Exception:  # noqa: BLE001
        return {"_error": "Пульт пайплайнов недоступен. Запустите локальный API урока 31."}
    try:
        payload = response.json()
    except ValueError:
        return {"_error": f"HTTP {response.status_code}: пустой ответ API"}
    if response.status_code >= 400:
        detail = payload.get("detail") if isinstance(payload, dict) else None
        return {"_error": str(detail or f"HTTP {response.status_code}")}
    return payload if isinstance(payload, dict) else {"data": payload}


def _icon(state: str) -> str:
    return {"done": "✅", "running": "⏳", "failed": "❌", "queued": "•"}.get(state, "•")


def _render_job(job: dict[str, Any]) -> None:
    status = job.get("status", "queued")
    labels = {"queued": "в очереди", "running": "выполняется", "done": "готово", "failed": "ошибка"}
    st.markdown(f"**Пайплайн:** {labels.get(str(status), str(status))}")
    for stage in job.get("stages") or []:
        detail = stage.get("detail") or ""
        st.markdown(
            f"- {_icon(str(stage.get('state', '')))} **{stage.get('name', 'Этап')}**"
            + (f" — {detail}" if detail else "")
        )
    if job.get("error"):
        st.error(str(job["error"]))
    result = job.get("result")
    if isinstance(result, dict) and status == "done":
        if result.get("dry_run"):
            st.info("Тестовый режим: изменения в репозиторий и VPS не отправлялись.")
        elif job.get("action") == "sync":
            st.success("Изменения синхронизированы с origin/main.")
        elif job.get("action") == "deploy":
            st.success("Workflow деплоя завершён успешно.")
        elif job.get("action") == "rebuild":
            st.success("Personal Notion удалён с VPS и развёрнут заново.")


def _wait_job(job_id: str, max_seconds: float = 75.0) -> dict[str, Any]:
    deadline = time.monotonic() + max_seconds
    job: dict[str, Any] = {"id": job_id, "status": "queued", "stages": []}
    while time.monotonic() < deadline:
        job = _request("GET", f"/api/pipeline/jobs/{job_id}")
        if job.get("_error"):
            return job
        if job.get("status") in {"done", "failed"}:
            return job
        time.sleep(1.0)
    return job


def _run(action: str, label: str) -> None:
    if action == "rebuild":
        st.warning(
            "Полное пересоздание: приложение и его SQLite-база на VPS будут удалены. "
            "Server-side .env сохраняется для повторного деплоя."
        )
    with st.spinner(f"Запускаю: {label}…"):
        started = _request(
            "POST", "/api/pipeline/run", json={"action": action, "confirm": True}
        )
    if started.get("_error"):
        st.error(started["_error"])
        return
    job_id = started.get("id")
    if not job_id:
        st.error("API не вернул идентификатор задания")
        return
    st.session_state["lesson31_job_id"] = job_id
    container = st.container(key="lesson31_job_result")
    placeholder = container.empty()
    job: dict[str, Any] = started
    deadline = time.monotonic() + 180.0
    while True:
        with placeholder.container():
            _render_job(job)
        if job.get("status") in {"done", "failed"} or job.get("_error"):
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(1.0)
        job = _request("GET", f"/api/pipeline/jobs/{job_id}")
    st.session_state["lesson31_displayed_job"] = job_id


def render() -> None:
    st.markdown(f"<style>{GHOST_CSS}</style>", unsafe_allow_html=True)
    st.markdown(
        """
        <div class="lesson31-hero">
          <h2>Personal Notion · управление деплоем</h2>
          <p>Локальный пульт урока 31 для Personal Notion. Синхронизация отправляет код
          в <code>Personal-Notion/main</code>, раскатка запускает GitHub Actions → VPS.
          Секреты и сырые логи сюда не попадают.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.container(key="lesson31_status"):
        status = _request("GET", "/api/status")
        if status.get("_error"):
            st.warning(status["_error"])
            st.caption(
                "Пульт работает на хосте и не публикуется наружу. "
                "Инструкция запуска — в Lesson 31/README.md."
            )
            return
        tools = status.get("tools") or {}
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Git", "готов" if tools.get("git") else "нет")
        c2.metric("GitHub CLI", "готов" if tools.get("gh") else "нет")
        c3.metric("Ветка", status.get("branch", "main"))
        c4.metric("Состояние", "clean" if status.get("clean") else "есть изменения")
        c5.metric("VPS", "готов" if status.get("vps_ready") else "не настроен")
        if status.get("dry_run"):
            st.warning("Включён тестовый режим: пайплайн только показывает этапы.")
        elif not status.get("branch_ok"):
            st.warning("Текущая ветка не совпадает с веткой пайплайна.")

    action_to_run: str | None = None
    btn1, btn2, btn3 = st.columns(3)
    with btn1:
        if st.button(
            "Синхронизировать Personal Notion",
            key="lesson31_sync",
            type="primary",
            use_container_width=True,
            help="git add → commit → push в Personal-Notion/main",
        ):
            action_to_run = "sync"
    with btn2:
        if st.button(
            "Раскатать Personal Notion на VPS",
            key="lesson31_deploy",
            use_container_width=True,
            help="Запуск workflow Personal-Notion deploy.yml и ожидание результата",
        ):
            action_to_run = "deploy"
    with btn3:
        if st.button(
            "Удалить и развернуть с нуля",
            key="lesson31_rebuild",
            use_container_width=True,
            help="Остановить сервис, удалить каталог приложения на VPS и запустить сборку/деплой Personal Notion заново",
            disabled=not bool(status.get("vps_ready")),
        ):
            action_to_run = "rebuild"
    if action_to_run == "sync":
        _run("sync", "синхронизация приложения")
    elif action_to_run == "deploy":
        _run("deploy", "раскатка на VPS")
    elif action_to_run == "rebuild":
        _run("rebuild", "полное удаление и развёртывание с нуля")

    st.caption(
        "Кнопки запускают пайплайн на локальной машине. "
        "Перед деплоем сначала выполните синхронизацию, чтобы workflow был в origin/main. "
        "«Удалить и развернуть с нуля» удаляет приложение и SQLite-базу на VPS, сохраняя server-side .env."
    )

    job_id = st.session_state.get("lesson31_job_id")
    if job_id and st.session_state.get("lesson31_displayed_job") != job_id:
        current = _request("GET", f"/api/pipeline/jobs/{job_id}")
        if not current.get("_error") and current.get("status") in {"running", "queued"}:
            with st.container(key="lesson31_running"):
                _render_job(current)
            if st.button("Обновить статус", key="lesson31_refresh"):
                updated = _request("GET", f"/api/pipeline/jobs/{job_id}")
                with st.container(key="lesson31_refreshed"):
                    _render_job(updated)
