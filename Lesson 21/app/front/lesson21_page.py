"""Урок 21: локальная индексация документов и сравнение chunking."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API = os.getenv("LESSON_21_API_BASE_URL", "http://localhost:8021").rstrip("/")
TIMEOUT = httpx.Timeout(120.0, connect=10.0)
STRATEGY_LABELS = {"fixed": "Фиксированный размер", "structure": "По структуре"}


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any] | list[Any]:
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.request(method, f"{API}{path}", **kwargs)
    except httpx.HTTPError as exc:
        return {"_error": f"API урока 21 недоступен: {exc}"}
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


def _render_status(status: dict[str, Any]) -> None:
    corpus = status.get("corpus") or {}
    storage = status.get("storage") or {}
    indexes = storage.get("indexes") or {}
    first, second, third, fourth = st.columns(4)
    first.metric("Документов", corpus.get("documents", 0))
    second.metric("Символов", f"{corpus.get('chars', 0):,}".replace(",", " "))
    third.metric("Оценка страниц", corpus.get("pages_estimate", 0))
    fourth.metric("Индексов готово", sum(1 for item in indexes.values() if item))
    st.caption(
        f"Источники: {', '.join(corpus.get('sources') or []) or '—'} · "
        f"SQLite: `{storage.get('data_dir', '—')}`"
    )
    for item in corpus.get("source_urls") or []:
        if item.get("url"):
            st.markdown(f"- [{item.get('source')}]({item.get('url')})")


def _render_comparison(data: dict[str, Any]) -> None:
    strategies = data.get("strategies") or {}
    if not strategies:
        st.info("Индексы ещё не собраны.")
        return
    rows = []
    for key in ("fixed", "structure"):
        item = strategies.get(key) or {}
        rows.append(
            {
                "стратегия": STRATEGY_LABELS.get(key, key),
                "чанков": item.get("chunks", 0),
                "средний размер": item.get("size_avg", 0),
                "мин": item.get("size_min", 0),
                "макс": item.get("size_max", 0),
                "разрывы предложений": item.get("sentence_breaks", 0),
                "разрывы функций": item.get("function_breaks", 0),
                "разрывы списков/таблиц": item.get("table_list_breaks", 0),
                "без контекста": item.get("contextless", 0),
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)
    delta = data.get("delta") or {}
    st.caption(
        "Δ structure − fixed: "
        f"чанков {delta.get('chunks', 0):+d} · "
        f"без контекста {delta.get('contextless', 0):+d} · "
        f"разрывы предложений {delta.get('sentence_breaks', 0):+d} · "
        f"функций {delta.get('function_breaks', 0):+d}"
    )
    for key in ("fixed", "structure"):
        examples = (strategies.get(key) or {}).get("examples") or []
        if examples:
            with st.expander(f"Примеры проблемных чанков · {STRATEGY_LABELS.get(key, key)}"):
                st.json(examples)


def _render_chunks() -> None:
    strategy = st.selectbox(
        "Стратегия",
        options=list(STRATEGY_LABELS),
        format_func=lambda value: STRATEGY_LABELS[value],
        key="l21_chunk_strategy",
    )
    data = _request("GET", "/api/chunks", params={"strategy": strategy, "limit": 200})
    if isinstance(data, dict) and data.get("_error"):
        st.error(data["_error"])
        return
    if not isinstance(data, dict):
        st.error("Неожиданный ответ API.")
        return
    chunks = data.get("chunks") or []
    st.caption(f"Показаны {len(chunks)} из {data.get('total', len(chunks))} чанков.")
    if not chunks:
        st.info("Чанков нет — соберите индекс.")
        return
    st.dataframe(
        [
            {
                "chunk_id": item.get("chunk_id"),
                "source": item.get("source"),
                "section": item.get("section"),
                "размер": item.get("size"),
                "тип": item.get("kind"),
                "контекст": "да" if item.get("has_heading") else "нет",
                "начало": (item.get("preview") or "")[:120],
            }
            for item in chunks
        ],
        use_container_width=True,
        hide_index=True,
    )
    selected = st.selectbox(
        "Открыть чанк",
        options=[item.get("chunk_id") for item in chunks],
        key="l21_chunk_open",
    )
    current = next((item for item in chunks if item.get("chunk_id") == selected), None)
    if current:
        st.caption(
            f"{current.get('source')} · {current.get('section')} · "
            f"{current.get('size')} символов · контекст: "
            f"{'да' if current.get('has_heading') else 'нет'}"
        )
        st.code(current.get("text") or "", language=None)


def _render_search() -> None:
    query = st.text_input("Поисковый запрос", value="оркестрация MCP", key="l21_query")
    first, second = st.columns([2, 1])
    strategy = first.selectbox(
        "Искать по индексу",
        options=list(STRATEGY_LABELS),
        format_func=lambda value: STRATEGY_LABELS[value],
        key="l21_search_strategy",
    )
    top_k = second.slider("Топ результатов", 1, 10, 5, key="l21_top_k")
    if st.button("Найти", type="primary", key="l21_search"):
        result = _request(
            "POST",
            "/api/search",
            json={"query": query, "strategy": strategy, "top_k": top_k},
        )
        st.session_state["l21_search_result"] = result
    result = st.session_state.get("l21_search_result")
    if not isinstance(result, dict):
        return
    if result.get("_error"):
        st.error(result["_error"])
        return
    for item in result.get("results") or []:
        st.markdown(
            f"**{item.get('score')}** · `{item.get('source')}` · "
            f"{item.get('section')} · {item.get('chunk_id')}"
        )
        st.caption((item.get("text") or "")[:500])


def render() -> None:
    st.markdown("## Урок 21. Индексация документов")
    st.caption(
        "Локальный корпус → две стратегии нарезки → эмбеддинги → два SQLite-индекса "
        "с метаданными и сравнительной аналитикой."
    )

    status = _request("GET", "/api/index/status")
    if isinstance(status, dict) and status.get("_error"):
        st.error(status["_error"])
        return
    if not isinstance(status, dict):
        st.error("API вернул неожиданный ответ.")
        return
    _render_status(status)
    if st.button("Пересобрать оба индекса", type="primary", key="l21_build"):
        with st.spinner("Нарезаем корпус и считаем эмбеддинги…"):
            result = _request("POST", "/api/index/build", json={})
        if isinstance(result, dict) and result.get("_error"):
            st.error(result["_error"])
        else:
            st.success("Оба индекса пересобраны.")
            st.session_state["l21_build_result"] = result
            st.rerun()

    tabs = st.tabs(["Сравнение стратегий", "Чанки", "Поиск"])
    with tabs[0]:
        data = _request("GET", "/api/comparison")
        if isinstance(data, dict) and data.get("_error"):
            st.info("Соберите индекс, чтобы увидеть сравнение.")
        elif isinstance(data, dict):
            _render_comparison(data)
    with tabs[1]:
        _render_chunks()
    with tabs[2]:
        _render_search()
