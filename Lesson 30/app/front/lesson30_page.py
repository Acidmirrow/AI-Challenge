"""Страница урока 30: гибрид локально + облако."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API_BASE = os.getenv("LESSON_30_API_BASE_URL", "http://localhost:8030").rstrip("/")
TIMEOUT = httpx.Timeout(900.0, connect=10.0)

GHOST_CSS = """
[data-stale="true"] {
    opacity: 0 !important;
    visibility: hidden !important;
    pointer-events: none !important;
    transition: none !important;
}
"""


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        with httpx.Client(base_url=API_BASE, timeout=TIMEOUT) as client:
            response = client.request(method, path, **kwargs)
    except Exception as exc:  # noqa: BLE001
        return {"_error": f"API урока 30 недоступен: {exc}"}
    try:
        payload = response.json()
    except ValueError:
        body = (response.text or "").strip()[:300]
        return {"_error": f"HTTP {response.status_code}: {body or 'пустой ответ API'}"}
    if response.status_code >= 400:
        detail = payload.get("detail") if isinstance(payload, dict) else None
        return {"_error": str(detail or f"HTTP {response.status_code}")}
    return payload if isinstance(payload, dict) else {"data": payload}


def _render_status() -> dict[str, Any]:
    health = _request("GET", "/api/health")
    if health.get("_error"):
        st.error(health["_error"])
        return {}
    local = health.get("local") or {}
    cloud = health.get("cloud") or {}
    c1, c2, c3 = st.columns(3)
    c1.metric("Локальная модель", "online" if local.get("reachable") else "offline")
    c2.metric("Облако", "готово" if cloud.get("configured") else "не настроено")
    c3.metric("Сценариев", health.get("scenarios", 20))
    st.caption(
        f"Локально: `{local.get('model', '—')}` · {local.get('context_length', '—')} токенов. "
        f"Облако: `{cloud.get('model', '—')}` только через серверный API."
    )
    return health


def _metrics(summary: dict[str, Any]) -> None:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Локально", summary.get("local", 0))
    c2.metric("В облако", summary.get("cloud", 0))
    c3.metric("Доля локальных", f"{summary.get('local_share', 0)}%")
    c4.metric("Не покинуло устройство", f"{summary.get('data_not_left_chars', 0)} симв.")
    c1, c2, c3 = st.columns(3)
    c1.metric("Фактическая стоимость облака", f"${summary.get('actual_cloud_cost_usd', 0):.6f}")
    c2.metric("Если всё в облако", f"${summary.get('all_cloud_cost_usd', 0):.6f}")
    c3.metric("Экономия", f"${summary.get('savings_usd', 0):.6f}")


def _rows(report: dict[str, Any]) -> None:
    rows = report.get("rows") or []
    st.dataframe(
        [
            {
                "№": item.get("id"),
                "Запрос": item.get("title"),
                "Приватный": "да" if item.get("private") else "—",
                "Сложность": item.get("complexity"),
                "Маршрут": item.get("route"),
                "Причина": item.get("reason"),
                "Локальная проверка": "ok" if item.get("local_ok") else "fail",
                "Ответ, симв.": len(item.get("answer") or ""),
                "Время, мс": item.get("latency_ms"),
            }
            for item in rows
        ],
        use_container_width=True,
        hide_index=True,
    )
    st.caption(
        "Локальный ответ сначала проверяется кодом: длина, структура, обязательные "
        "термины и отказ. Только после провала и при доступном облаке выполняется fallback."
    )


def _rules() -> None:
    st.markdown(
        "### Правило в коде\n"
        "1. **Приватность:** запрос с PII/финансовыми/HR-данными никогда не уходит "
        "в облако; локальный ответ остаётся на устройстве.\n"
        "2. **Офлайн:** при выключенной сети облачный fallback запрещён; UI явно "
        "показывает режим «только локально».\n"
        "3. **Локально сначала:** простой запрос принимается локально, если ответ "
        "непустой, не отказ и проходит минимальную проверку.\n"
        "4. **Облако только fallback:** сложный/длинный запрос идёт в облако лишь "
        "после провала локальной проверки. Ключ находится на сервере.\n"
        "5. **Аудит:** каждый запрос сохраняет маршрут, причину, usage и стоимость."
    )


def render() -> None:
    st.markdown(f"<style>{GHOST_CSS}</style>", unsafe_allow_html=True)
    st.title("Урок 30. Гибрид: локально + облако")
    st.caption(
        "Локальная Qwen первой обрабатывает запрос; код проверяет ответ и только "
        "при провале вызывает облако. Приватные данные и офлайн остаются локально."
    )
    health = _render_status()
    if not health:
        return
    offline = st.checkbox(
        "Офлайн-режим: облако запрещено",
        value=False,
        help="Имитирует отсутствие сети: fallback в облако не выполняется.",
    )
    mode = "Офлайн: только локальная модель" if offline else "Гибрид: локальная + облако"
    st.info(f"Текущий режим: **{mode}**" if health.get("local", {}).get("reachable") else "Локальная модель недоступна")
    if st.button("Прогнать 20 запросов", type="primary", use_container_width=True):
        with st.spinner("Маршрутизация 20 запросов: локальная проверка и облачный fallback…"):
            result = _request("POST", "/api/run", json={"offline": offline})
        if result.get("_error"):
            st.error(result["_error"])
        else:
            st.session_state["l30_report"] = result
            st.success("Прогон завершён.")
    report = st.session_state.get("l30_report")
    if report is None:
        saved = _request("GET", "/api/report")
        if not saved.get("_error"):
            report = saved
            st.session_state["l30_report"] = report
    if report:
        st.caption(
            f"Отчёт от {report.get('generated_at', '—')} · режим: "
            f"{report.get('mode', '—')} · офлайн: {'да' if report.get('offline') else 'нет'}"
        )
        _metrics(report.get("summary") or {})
        tabs = st.tabs(["Маршруты", "Правило", "Приватность"])
        with tabs[0]:
            _rows(report)
        with tabs[1]:
            _rules()
        with tabs[2]:
            st.markdown(
                "**Данные, которые не покинули устройство:** все запросы с маршрутом "
                "`local`; для приватных запросов облачный fallback заблокирован кодом.\n\n"
                "Ключ облачного провайдера находится только в `Lesson 30/app/config/"
                "secrets.properties` на сервере; в браузер и клиентский JS он не попадает."
            )
    else:
        st.info("Нажмите «Прогнать 20 запросов», чтобы получить отчёт.")
        _rules()
