"""Интерфейс урока 26: локальная LLM, замеры и границы железа."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API = os.getenv("LESSON_26_API_BASE_URL", "http://localhost:8026").rstrip("/")
TIMEOUT = httpx.Timeout(900.0, connect=10.0)


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.request(method, f"{API}{path}", **kwargs)
    except httpx.HTTPError as exc:
        return {"_error": f"API урока 26 недоступен: {exc}"}
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = response.text
        return {"_error": f"{response.status_code}: {detail}"}
    try:
        return response.json()
    except ValueError:
        return {"_error": "API вернул не JSON"}


def _metric_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        out.append(
            {
                "Запрос": row.get("id") or row.get("label"),
                "Сложность": row.get("difficulty") or "—",
                "Символов в промпте": row.get("prompt_chars"),
                "Prompt tokens": row.get("prompt_tokens"),
                "Completion tokens": row.get("completion_tokens"),
                "Время, с": row.get("elapsed_s"),
                "Токенов/с": row.get("tokens_per_second"),
                "RAM, ГБ": row.get("ram_gb"),
                "Max tokens": row.get("request", {}).get("max_tokens") or row.get("max_tokens"),
            }
        )
    return out


def _render_overview(status: dict[str, Any], measurements: dict[str, Any]) -> None:
    local = status.get("local") or {}
    hardware = measurements.get("hardware") or {}
    with st.container(key="l26_status"):
        first, second, third, fourth = st.columns(4)
        first.metric("LM Studio", "онлайн" if local.get("reachable") else "офлайн")
        second.metric("Модель", local.get("selected_model") or "—")
        third.metric("RAM хоста", f"{hardware.get('ram_gb', '—')} ГБ")
        fourth.metric("Моделей", len(local.get("models") or []))
    st.markdown(
        """
        <style>
        .st-key-l26_status [data-testid="stMetricValue"] {
            font-size: 1.05rem !important;
            line-height: 1.15 !important;
        }
        .st-key-l26_status [data-testid="stMetricLabel"] {
            font-size: .70rem !important;
        }
        .st-key-l26_status [data-testid="stMetricLabel"] p {
            font-size: .70rem !important;
        }
        .st-key-l26_status [data-testid="stMetric"] {
            padding: .20rem .10rem .25rem !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.caption(
        f"Endpoint: `{local.get('base_url', '—')}` · "
        f"задержка /v1/models: {local.get('elapsed_ms', '—')} мс"
    )
    if not local.get("reachable"):
        st.error(
            "LM Studio недоступен. Запустите сервер:\n\n"
            "```bash\n~/.lmstudio/bin/lms server start\n```"
        )
        if local.get("error"):
            st.code(str(local["error"]))
        return
    models = local.get("models") or []
    if models:
        st.dataframe(
            [
                {
                    "id": item.get("id"),
                    "owned_by": item.get("owned_by"),
                }
                for item in models
            ],
            use_container_width=True,
            hide_index=True,
        )
    st.markdown("### Железо и модель")
    if hardware:
        st.json(hardware, expanded=False)
    else:
        st.info("Файл `data/measurements.json` ещё не создан.")
    st.markdown(
        "Этот урок не обращается к облачному провайдеру: все ответы идут через "
        "локальный OpenAI-совместимый endpoint LM Studio."
    )


def _render_prompts(status: dict[str, Any]) -> None:
    local = status.get("local") or {}
    if not local.get("reachable"):
        st.error("Сначала запустите LM Studio и загрузите модель.")
        return
    prompts = _request("GET", "/api/prompts")
    items = prompts.get("prompts") or []
    st.markdown(
        "Три запроса разной сложности: короткий факт, объяснение и план под "
        "ограничения железа. Замеры делаются на одном загруженном сервере."
    )
    for item in items:
        with st.expander(
            f"{item.get('id')} · {item.get('difficulty')} · {item.get('title')}"
        ):
            st.code(item.get("prompt") or "")
    if st.button("Запустить 3 запроса", type="primary", key="l26_run_three"):
        with st.spinner("Локальная модель генерирует три ответа…"):
            result = _request("POST", "/api/benchmark/three")
        st.session_state["l26_benchmark"] = result
    result = st.session_state.get("l26_benchmark")
    if not isinstance(result, dict):
        return
    if result.get("_error"):
        st.error(result["_error"])
        return
    rows = result.get("three_prompts") or []
    st.dataframe(_metric_rows(rows), use_container_width=True, hide_index=True)
    st.caption(
        "Токены/с = completion_tokens / общее время запроса. Первый запрос может "
        "включать дополнительную инициализацию после загрузки модели."
    )
    for row in rows:
        st.markdown(f"### {row.get('id')} · {row.get('title')}")
        st.markdown(row.get("response") or "_(пустой ответ)_")
        st.caption(
            f"model: `{row.get('model')}` · completion: {row.get('completion_tokens')} · "
            f"{row.get('tokens_per_second')} tok/s · {row.get('elapsed_s')} с"
        )
    st.markdown("### Свой запрос")
    custom = st.text_area(
        "Текст запроса",
        value="Объясни, зачем измерять время загрузки локальной модели.",
        height=90,
        key="l26_custom",
    )
    max_tokens = st.slider("max_tokens", 64, 4096, 2048, 64, key="l26_max_tokens")
    if st.button("Отправить в локальную модель", key="l26_chat"):
        with st.spinner("Генерация…"):
            response = _request(
                "POST",
                "/api/chat",
                json={"prompt": custom, "max_tokens": max_tokens, "temperature": 0.2},
            )
        st.session_state["l26_custom_result"] = response
    response = st.session_state.get("l26_custom_result")
    if isinstance(response, dict):
        if response.get("_error"):
            st.error(response["_error"])
        else:
            st.markdown(response.get("response") or "_(пусто)_")
            st.caption(
                f"{response.get('completion_tokens')} completion tokens · "
                f"{response.get('tokens_per_second')} tok/s · "
                f"{response.get('elapsed_s')} с"
            )


def _render_measurements(measurements: dict[str, Any]) -> None:
    if not measurements.get("available"):
        st.warning(
            "Замеры ещё не сохранены. Запустите хост-скрипт из README; "
            "он создаст `Lesson 26/app/data/measurements.json`."
        )
        return
    hardware = measurements.get("hardware") or {}
    st.markdown("### Железо")
    st.json(hardware, expanded=False)
    models = measurements.get("models") or []
    if models:
        st.markdown("### Модели и бюджет")
        st.dataframe(
            [
                {
                    "Модель": item.get("name"),
                    "Параметры": item.get("params"),
                    "Квантование": item.get("quantization"),
                    "Размер, ГБ": item.get("disk_gb"),
                    "Статус": item.get("status"),
                    "RAM при генерации, ГБ": item.get("ram_gb"),
                    "Ошибка": item.get("error"),
                }
                for item in models
            ],
            use_container_width=True,
            hide_index=True,
        )
    st.markdown("### Загрузка")
    load = measurements.get("load") or {}
    first, second, third = st.columns(3)
    first.metric("Первый запуск", f"{load.get('first_s', '—')} с")
    second.metric("Повторный запуск", f"{load.get('subsequent_s', '—')} с")
    third.metric("Токенов/с", load.get("tokens_per_second", "—"))
    st.caption(load.get("note") or "")
    rows = measurements.get("generation") or []
    if rows:
        st.markdown("### 3 запроса")
        st.dataframe(_metric_rows(rows), use_container_width=True, hide_index=True)
        with st.expander("Ответы модели"):
            for row in rows:
                st.markdown(f"**{row.get('id')} · {row.get('difficulty')}**")
                st.markdown(row.get("response") or "_(пусто)_")
    short_long = measurements.get("short_vs_long") or []
    if short_long:
        st.markdown("### Короткий и длинный промпт")
        st.dataframe(_metric_rows(short_long), use_container_width=True, hide_index=True)
        st.caption(
            "При одинаковом max_tokens длинный промпт добавляет время на обработку "
            "входа и увеличивает prompt tokens."
        )
    contexts = measurements.get("contexts") or []
    if contexts:
        st.markdown("### Контекст")
        st.dataframe(
            [
                {
                    "Контекст": row.get("context"),
                    "Статус": row.get("status"),
                    "Загрузка, с": row.get("load_s"),
                    "Токенов/с": row.get("tokens_per_second"),
                    "Ошибка": row.get("error"),
                }
                for row in contexts
            ],
            use_container_width=True,
            hide_index=True,
        )


def _render_boundaries(measurements: dict[str, Any]) -> None:
    st.markdown("### Где заканчивается железо")
    boundaries = measurements.get("boundaries") or []
    if not boundaries:
        st.info("Границы ещё не записаны в `measurements.json`.")
    for item in boundaries:
        st.markdown(f"**{item.get('kind')}:** {item.get('result')}")
        if item.get("detail"):
            st.caption(item["detail"])
    st.markdown(
        "Правило: модель считается рабочей, если она загрузилась, отвечает через "
        "HTTP и не вызывает заметного свопа/фриза. Один только размер файла не "
        "доказывает, что модель помещается в RAM."
    )


def _render_rules() -> None:
    st.markdown(
        "**Почему локально:** нет сетевой зависимости и оплаты за токены, но "
        "железо становится жёстким ограничением.\n\n"
        "**Что мерить:** размер весов на диске, свободную RAM до загрузки, "
        "фактическую RAM во время генерации, prompt/completion tokens, время "
        "загрузки и токены в секунду.\n\n"
        "**Первый и последующие запуски:** первый включает чтение весов и "
        "инициализацию backend; последующие быстрее, пока модель остаётся в памяти.\n\n"
        "**Контекст:** KV-кэш растёт с контекстом; при увеличении контекста "
        "увеличивается RAM и падает скорость. Нужно фиксировать не только "
        "«влезло/не влезло», но и момент, когда генерация стала практически "
        "непригодной."
    )


def render() -> None:
    st.markdown("## Урок 26. Запуск локальной LLM и бюджет железа")
    st.caption(
        "LM Studio + OpenAI-совместимый API на localhost. Три запроса, замеры "
        "RAM/токенов/скорости и границы, за которыми модель уже не работает."
    )
    status = _request("GET", "/api/health")
    if status.get("_error"):
        st.error(status["_error"])
        return
    measurements = _request("GET", "/api/measurements") or {}
    views = ["Обзор", "3 запроса", "Замеры", "Границы", "Правила"]
    view = st.radio(
        "Раздел",
        views,
        horizontal=True,
        key="l26_view",
        label_visibility="collapsed",
    )
    st.markdown(
        """
        <style>
        .st-key-l26_view [role="radiogroup"] {
            gap: .45rem;
            border-bottom: 1px solid rgba(128,128,128,.22);
            padding-bottom: .25rem;
            margin-bottom: .7rem;
        }
        .st-key-l26_view label { padding: .22rem .15rem !important; opacity: .58; }
        .st-key-l26_view label:has(input:checked) {
            opacity: 1; font-weight: 650; border-bottom: 2px solid #ffb268;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    if view == views[0]:
        _render_overview(status, measurements)
    elif view == views[1]:
        _render_prompts(status)
    elif view == views[2]:
        _render_measurements(measurements)
    elif view == views[3]:
        _render_boundaries(measurements)
    else:
        _render_rules()
