"""Урок 24: ответы с источниками, цитатами и анти-галлюцинациями."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API = os.getenv("LESSON_24_API_BASE_URL", "http://localhost:8024").rstrip("/")
TIMEOUT = httpx.Timeout(600.0, connect=10.0)


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.request(method, f"{API}{path}", **kwargs)
    except httpx.HTTPError as exc:
        return {"_error": f"API урока 24 недоступен: {exc}"}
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


def _badge(value: bool | None) -> str:
    if value is None:
        return "—"
    return "✅" if value else "❌"


def _render_status(data: dict[str, Any]) -> None:
    index = data.get("index") or {}
    corpus = index.get("corpus") or {}
    structure = index.get("structure") or {}
    fixed = index.get("fixed") or {}
    provider = data.get("provider") or {}
    first, second, third, fourth = st.columns(4)
    first.metric("Документов", corpus.get("documents", 0))
    second.metric("Structure-чанков", structure.get("chunks", 0))
    third.metric("Fixed-чанков", fixed.get("chunks", 0))
    fourth.metric("LLM", "готов" if provider.get("configured") else "нет ключа")
    st.caption(
        f"{provider.get('provider', '—')} · `{provider.get('model', '—')}` · "
        f"в поиске: {structure.get('searchable_chunks', 0)}"
    )
    for item in corpus.get("source_urls") or []:
        if item.get("url"):
            st.markdown(f"- [{item.get('source')}]({item.get('url')})")


def _controls(key: str, defaults: dict[str, Any]) -> tuple[int, float]:
    top_k = st.slider(
        "Сколько чанков передать в контекст",
        1,
        12,
        int(defaults.get("top_k", 5)),
        key=f"{key}_top",
    )
    threshold = st.slider(
        "Порог релевантности",
        0.0,
        0.8,
        float(defaults.get("threshold", 0.27)),
        0.01,
        key=f"{key}_threshold",
        help="Если лучший результат ниже порога, ответ будет «Не знаю» без вызова модели.",
    )
    return top_k, threshold


def _render_verification(verification: dict[str, Any]) -> None:
    first, second, third, fourth = st.columns(4)
    first.metric("Источники", "✅" if verification.get("sources_present") else "❌")
    second.metric("Цитаты", "✅" if verification.get("quotes_present") else "❌")
    third.metric(
        "Цитаты подтверждены",
        f"{verification.get('quotes_verified', 0)}/{verification.get('quotes_total', 0)}",
    )
    fourth.metric(
        "Смысл ответа",
        _badge(verification.get("answer_supported")),
    )
    if verification.get("gate_triggered"):
        st.warning(
            "Сработал порог релевантности: модель не вызывалась, ответ «Не знаю»."
        )
    if verification.get("parse_error"):
        st.warning(f"JSON модели не разобран: {verification['parse_error']}")
    if verification.get("llm_error"):
        st.error(f"Ошибка LLM: {verification['llm_error']}")


def _render_sources(sources: list[dict[str, Any]]) -> None:
    st.markdown("#### Источники")
    if not sources:
        st.caption("Источники не возвращены.")
        return
    rows = [
        {
            "id": source.get("source_id"),
            "документ": source.get("source"),
            "раздел": source.get("section"),
            "chunk": source.get("chunk_id"),
        }
        for source in sources
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)


def _render_quotes(quotes: list[dict[str, Any]]) -> None:
    st.markdown("#### Цитаты")
    if not quotes:
        st.caption("Цитаты не возвращены.")
        return
    for number, quote in enumerate(quotes, start=1):
        st.markdown(
            f"**{number}. {_badge(quote.get('verified'))} {quote.get('source_id')}** · "
            f"`{quote.get('source')}` · `{quote.get('chunk_id')}`"
        )
        st.markdown(f"> {quote.get('text')}")
        if not quote.get("verified"):
            st.warning("Цитата не найдена в исходном чанке дословно.")


def _render_results(results: list[dict[str, Any]]) -> None:
    with st.expander("Показать найденные чанки и оценки"):
        for number, item in enumerate(results, start=1):
            st.markdown(
                f"**{number}. {item.get('section') or item.get('title')}** · "
                f"`{item.get('source')}` · `{item.get('chunk_id')}`"
            )
            st.caption(
                f"score: {item.get('combined_score')} · "
                f"vector: {item.get('vector_score')} · "
                f"BM25: {item.get('lexical_score')} · size: {item.get('size')}"
            )
            st.caption((item.get("text") or "")[:700])


def _render_question_tab(status: dict[str, Any], defaults: dict[str, Any]) -> None:
    questions = _request("GET", "/api/questions")
    if isinstance(questions, dict) and questions.get("_error"):
        st.error(questions["_error"])
        return
    items = questions.get("questions") or []
    options = ["— свой вопрос —"] + [
        f"{item.get('id')}. {'[ловушка] ' if item.get('kind') == 'trap' else ''}{item.get('question')}"
        for item in items
    ]
    selected = st.selectbox("Вопрос", options, key="l24_question")
    control_id = None
    if selected != "— свой вопрос —":
        control_id = int(selected.split(".", 1)[0])
        control = next((item for item in items if item.get("id") == control_id), None)
        if control:
            st.caption(
                f"Тип: **{control.get('kind')}** · ожидание: {control.get('expected')}"
            )
    custom = st.text_input(
        "Свой вопрос",
        placeholder="Например: что означает MTTR в DORA?",
        key="l24_custom",
    )
    top_k, threshold = _controls("l24_ask", defaults)
    if st.button("Ответить с источниками", type="primary", key="l24_ask_button"):
        payload: dict[str, Any] = {
            "top_k": top_k,
            "threshold": threshold,
            "candidate_k": max(12, top_k),
        }
        if control_id:
            payload["question_id"] = control_id
        elif custom.strip():
            payload["question"] = custom.strip()
        else:
            st.warning("Выберите вопрос или введите свой.")
            return
        with st.spinner("Ищу чанки, проверяю цитаты и формирую ответ…"):
            result = _request("POST", "/api/ask", json=payload)
        st.session_state["l24_answer"] = result
    result = st.session_state.get("l24_answer")
    if not isinstance(result, dict):
        return
    if result.get("_error"):
        st.error(result["_error"])
        return
    st.markdown(f"### {result.get('question')}")
    st.caption(
        f"Тип: **{result.get('kind')}** · релевантность: "
        f"{result.get('relevance_score')} · порог: {result.get('threshold')}"
    )
    _render_verification(result.get("verification") or {})
    st.markdown("#### Ответ")
    st.markdown(result.get("answer") or "_(пустой ответ)_")
    _render_sources(result.get("sources") or [])
    _render_quotes(result.get("quotes") or [])
    _render_results(result.get("results") or [])


def _render_evaluation_tab(defaults: dict[str, Any]) -> None:
    st.markdown(
        "15 вопросов: **10 контрольных** и **5 ловушек**, ответа на которые в базе нет."
    )
    top_k, threshold = _controls("l24_eval", defaults)
    if st.button("Прогнать 15 вопросов", type="primary", key="l24_evaluate"):
        with st.spinner("15 ответов модели, проверка источников и цитат…"):
            result = _request(
                "POST",
                "/api/evaluate",
                json={
                    "candidate_k": max(12, top_k),
                    "top_k": top_k,
                    "threshold": threshold,
                },
            )
        st.session_state["l24_evaluation"] = result
    result = st.session_state.get("l24_evaluation")
    if not isinstance(result, dict):
        return
    if result.get("_error"):
        st.error(result["_error"])
        return
    summary = result.get("summary") or {}
    first, second, third, fourth = st.columns(4)
    first.metric(
        "Источники в ответах",
        f"{summary.get('control_sources_present', 0)}/10",
    )
    second.metric(
        "Цитаты в ответах",
        f"{summary.get('control_quotes_present', 0)}/10",
    )
    third.metric(
        "Цитаты подтверждены",
        f"{summary.get('quote_verified', 0)}/{summary.get('quote_total', 0)}",
    )
    fourth.metric(
        "Не подтверждено",
        f"{summary.get('quote_unverified_rate', 0):.0%}",
    )
    first, second, third, fourth = st.columns(4)
    first.metric("Смысл совпал", f"{summary.get('control_answer_supported', 0)}/10")
    second.metric("Ловушки: не знаю", f"{summary.get('trap_refused', 0)}/5")
    third.metric("Ловушки: сочинено", f"{summary.get('trap_fabricated', 0)}/5")
    fourth.metric("Сработал порог", summary.get("gate_refusals", 0))

    st.markdown("#### Все 15 вопросов")
    rows = []
    for item in result.get("questions") or []:
        verification = item.get("verification") or {}
        rows.append(
            {
                "№": item.get("id"),
                "Тип": "ловушка" if item.get("kind") == "trap" else "контроль",
                "Вопрос": (item.get("question") or "")[:70],
                "Источники": bool(item.get("sources")),
                "Цитаты": f"{verification.get('quotes_verified', 0)}/"
                f"{verification.get('quotes_total', 0)}",
                "Не знаю": _badge(verification.get("refused")),
                "Смысл": _badge(verification.get("answer_supported")),
                "Сочинено": _badge(verification.get("fabricated")),
                "Порог": _badge(item.get("gate_triggered")),
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.caption(
        "«Смысл» проверяется по терминам ответа и подтверждённым цитатам; "
        "«Сочинено» относится к вопросам-ловушкам."
    )
    with st.expander("Показать ответы и цитаты"):
        for item in result.get("questions") or []:
            st.markdown(f"**{item.get('id')}. {item.get('question')}**")
            st.markdown(item.get("answer") or "_(пусто)_")
            for quote in item.get("quotes") or []:
                st.markdown(
                    f"> {quote.get('text')}  \n"
                    f"— {quote.get('source')} · {quote.get('chunk_id')} · "
                    f"{_badge(quote.get('verified'))}"
                )


def _render_help() -> None:
    st.markdown(
        "**Источники** — только реальные чанки из выдачи: документ, раздел и `chunk_id`.\n\n"
        "**Цитаты** проверяются дословно по нормализованному тексту исходного чанка. "
        "Если цитата не найдена, она помечается ❌ и попадает в долю неподтверждённых.\n\n"
        "**Порог релевантности** — если максимальный combined score ниже порога, "
        "ассистент не вызывает LLM и обязан вернуть «Не знаю» с просьбой уточнить вопрос.\n\n"
        "**Вопросы-ловушки** нужны для проверки анти-галлюцинаций: в базе нет ответа, "
        "но тема похожа. Считаются два исхода: «не знаю» и сочинённый ответ."
    )


def render() -> None:
    st.markdown("## Урок 24. Цитаты, источники и анти-галлюцинации")
    st.caption(
        "RAG обязан вернуть ответ, источники и дословные цитаты. "
        "Слабый контекст превращается в «Не знаю», а ловушки проверяют выдумывание."
    )
    status = _request("GET", "/api/index/status")
    if isinstance(status, dict) and status.get("_error"):
        st.error(status["_error"])
        if st.button("Пересобрать индексы", key="l24_rebuild_retry"):
            rebuilt = _request("POST", "/api/index/build")
            if isinstance(rebuilt, dict) and rebuilt.get("_error"):
                st.error(rebuilt["_error"])
            else:
                st.rerun()
        return
    if not isinstance(status, dict):
        st.error("API вернул неожиданный ответ.")
        return
    _render_status(status)
    defaults = (status.get("index") or {}).get("defaults") or {}
    st.session_state["l24_defaults"] = defaults
    if not (status.get("provider") or {}).get("configured"):
        st.warning(
            "LLM не настроен: добавьте ключ в `Lesson 24/app/config/secrets.properties` "
            "и перезапустите API."
        )
    if st.button("Пересобрать индексы", key="l24_rebuild"):
        with st.spinner("Пересобираю индексы…"):
            rebuilt = _request("POST", "/api/index/build")
        if isinstance(rebuilt, dict) and rebuilt.get("_error"):
            st.error(rebuilt["_error"])
        else:
            st.success("Индексы пересобраны.")
            st.rerun()

    views = ["Вопрос", "15 вопросов", "Правила"]
    view = st.radio(
        "Раздел",
        views,
        horizontal=True,
        key="l24_view",
        label_visibility="collapsed",
    )
    st.markdown(
        """
        <style>
        .st-key-l24_view [role="radiogroup"] {
            gap: .45rem;
            border-bottom: 1px solid rgba(128,128,128,.22);
            padding-bottom: .25rem;
            margin-bottom: .7rem;
        }
        .st-key-l24_view label { padding: .22rem .15rem !important; opacity: .58; }
        .st-key-l24_view label:has(input:checked) {
            opacity: 1; font-weight: 650; border-bottom: 2px solid #ffb268;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    if view == views[0]:
        _render_question_tab(status, defaults)
    elif view == views[1]:
        _render_evaluation_tab(defaults)
    else:
        _render_help()
