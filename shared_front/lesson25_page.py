"""Мини-чат урока 25: история, RAG, память задачи и восстановление вопроса."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API = os.getenv("LESSON_25_API_BASE_URL", "http://localhost:8025").rstrip("/")
TIMEOUT = httpx.Timeout(900.0, connect=10.0)
DEFAULT_GOAL = (
    "Понять, как внедрить AI-Disrupt PDLC в команду, не меняя текущий SDLC, "
    "и какие метрики DORA покажут результат."
)
DEFAULT_CONSTRAINTS = (
    "Только источники из базы; не менять текущий стек; отвечать по-русски и кратко."
)


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.request(method, f"{API}{path}", **kwargs)
    except httpx.HTTPError as exc:
        return {"_error": f"API урока 25 недоступен: {exc}"}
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


def _badge(value: Any) -> str:
    if value is None:
        return "—"
    return "✅" if value else "❌"


def _new_session(goal: str, constraints: str, title: str = "RAG-диалог") -> str | None:
    result = _request(
        "POST",
        "/api/sessions",
        json={"title": title, "goal": goal, "constraints": constraints},
    )
    if result.get("_error"):
        st.error(result["_error"])
        return None
    session = result.get("session") or {}
    session_id = session.get("id")
    if not session_id:
        st.error("API не вернул id сессии.")
        return None
    st.session_state["l25_session_id"] = session_id
    return session_id


def _session_id() -> str | None:
    session_id = st.session_state.get("l25_session_id")
    if not session_id:
        session_id = _new_session(DEFAULT_GOAL, DEFAULT_CONSTRAINTS)
    return session_id


def _render_status(status: dict[str, Any]) -> None:
    index = status.get("index") or {}
    corpus = index.get("corpus") or {}
    structure = index.get("structure") or {}
    provider = status.get("provider") or {}
    memory = status.get("memory") or {}
    first, second, third, fourth = st.columns(4)
    first.metric("Документов", corpus.get("documents", 0))
    second.metric("Чанков в поиске", structure.get("searchable_chunks", 0))
    third.metric("Сессий в памяти", memory.get("sessions", 0))
    fourth.metric("LLM", "готов" if provider.get("configured") else "нет ключа")
    st.caption(
        f"{provider.get('provider', '—')} · `{provider.get('model', '—')}` · "
        "память задачи сохраняется в SQLite"
    )


def _render_memory(memory: dict[str, Any]) -> None:
    st.markdown("### Память задачи")
    goal = memory.get("goal") or "—"
    constraints = memory.get("constraints") or "—"
    st.markdown(f"**Цель:** {goal}")
    st.caption(f"**Ограничения:** {constraints}")
    clarified = memory.get("clarified") or []
    if clarified:
        with st.expander(f"Что уже уточнено ({len(clarified)})", expanded=False):
            for item in clarified[-8:]:
                st.markdown(f"- {item}")
    else:
        st.caption("Уточнений пока нет — задайте первый вопрос.")


def _render_sources(sources: list[dict[str, Any]]) -> None:
    if not sources:
        st.caption("Источники не возвращены: ответ не опирается на найденный чанк.")
        return
    st.markdown("**Источники**")
    st.dataframe(
        [
            {
                "id": item.get("source_id"),
                "документ": item.get("source"),
                "раздел": item.get("section"),
                "chunk_id": item.get("chunk_id"),
            }
            for item in sources
        ],
        use_container_width=True,
        hide_index=True,
    )


def _render_quotes(quotes: list[dict[str, Any]]) -> None:
    if not quotes:
        return
    with st.expander(f"Цитаты ({len(quotes)})"):
        for quote in quotes:
            st.markdown(
                f"{_badge(quote.get('verified'))} **{quote.get('source_id')}** · "
                f"`{quote.get('source')}` · `{quote.get('chunk_id')}`"
            )
            st.markdown(f"> {quote.get('text')}")


def _render_retrieval(retrieval: dict[str, Any]) -> None:
    if not retrieval:
        return
    original = retrieval.get("original") or {}
    restored = retrieval.get("restored") or {}
    st.markdown(
        f"**Поиск:** оригинал {_badge(original.get('hit'))} · "
        f"восстановленный {_badge(restored.get('hit'))}"
    )
    st.caption(f"Оригинал: `{original.get('query', '')[:300]}`")
    st.caption(f"Восстановлено: `{restored.get('query', '')[:300]}`")
    with st.expander("Топ выдачи до и после"):
        left, right = st.columns(2)
        for column, title, data in (
            (left, "Оригинальный вопрос", original),
            (right, "Восстановленный вопрос", restored),
        ):
            with column:
                st.markdown(f"**{title}**")
                for item in (data.get("top") or [])[:3]:
                    st.caption(
                        f"{item.get('source')} · {item.get('section')} · "
                        f"{item.get('chunk_id')}"
                    )


def _render_message(item: dict[str, Any]) -> None:
    role = item.get("role")
    if role == "user":
        st.chat_message("user").markdown(item.get("content") or "")
        return
    with st.chat_message("assistant"):
        st.markdown(item.get("content") or "_(пустой ответ)_")
        restored = item.get("restored_query") or ""
        retrieval = item.get("retrieval") or {}
        restoration = retrieval.get("restoration") or {}
        if restoration.get("incomplete"):
            st.caption(f"Вопрос для поиска: {restored[:500]}")
        _render_sources(item.get("sources") or [])
        _render_quotes(item.get("quotes") or [])
        _render_retrieval(retrieval)


def _render_new_session() -> None:
    with st.expander("Новая задача и память", expanded=False):
        with st.form("l25_new_session"):
            goal = st.text_area("Цель диалога", value=DEFAULT_GOAL, height=80)
            constraints = st.text_area(
                "Ограничения", value=DEFAULT_CONSTRAINTS, height=70
            )
            submitted = st.form_submit_button("Начать новый диалог")
        if submitted:
            if _new_session(goal.strip(), constraints.strip(), "Новая задача"):
                st.session_state.pop("l25_scenario_result", None)
                st.rerun()


def _render_chat(status: dict[str, Any]) -> None:
    session_id = _session_id()
    if not session_id:
        return
    data = _request("GET", f"/api/sessions/{session_id}")
    if data.get("_error"):
        st.error(data["_error"])
        return
    memory = data.get("session") or {}
    _render_memory(memory)
    if st.button("Очистить и начать заново", key="l25_new"):
        _new_session(DEFAULT_GOAL, DEFAULT_CONSTRAINTS)
        st.rerun()
    messages = data.get("messages") or []
    if not messages:
        st.info(
            "Задайте вопрос внизу. В диалоге можно писать «а как это настроить?» — "
            "поисковый вопрос будет восстановлен из предыдущих реплик."
        )
    for item in messages:
        _render_message(item)
    prompt = st.chat_input("Сообщение… (Enter — отправить)")
    if prompt:
        with st.spinner("Восстанавливаю вопрос, ищу контекст и отвечаю…"):
            result = _request(
                "POST",
                "/api/chat",
                json={
                    "session_id": session_id,
                    "message": prompt.strip(),
                    "candidate_k": 12,
                    "top_k": 5,
                    "threshold": 0.27,
                },
            )
        if result.get("_error"):
            st.error(result["_error"])
        else:
            st.session_state["l25_last"] = result
            st.rerun()


def _render_scenarios(status: dict[str, Any]) -> None:
    scenario_data = _request("GET", "/api/scenarios")
    if scenario_data.get("_error"):
        st.error(scenario_data["_error"])
        return
    scenarios = scenario_data.get("scenarios") or []
    st.markdown(
        "Два сценария по **15 реплик пользователя**; в каждом **5 вопросов**, "
        "где предмет назван только в предыдущих сообщениях."
    )
    for item in scenarios:
        st.markdown(
            f"**{item.get('title')}** · {item.get('messages')} реплик · "
            f"{item.get('incomplete')} неполных"
        )
        st.caption(f"Цель: {item.get('goal')}")
    st.warning(
        "Полный прогон делает 30 ответов модели и может занять несколько минут. "
        "Он нужен для честного сравнения поиска до и после восстановления."
    )
    if st.button(
        "Прогнать оба сценария",
        type="primary",
        key="l25_run_scenarios",
    ):
        with st.spinner("Прогоняю два диалога по 15 реплик…"):
            result = _request("POST", "/api/scenarios/run", json={})
        st.session_state["l25_scenario_result"] = result
    result = st.session_state.get("l25_scenario_result")
    if not isinstance(result, dict):
        return
    if result.get("_error"):
        st.error(result["_error"])
        return
    summary = result.get("summary") or {}
    first, second, third, fourth = st.columns(4)
    first.metric(
        "Нужный чанк: оригинал",
        f"{summary.get('original_hits', 0)}/{summary.get('checked', 0)}",
    )
    second.metric(
        "Нужный чанк: восстановлено",
        f"{summary.get('restored_hits', 0)}/{summary.get('checked', 0)}",
    )
    third.metric("Ответов с источниками", summary.get("sources_present", 0))
    fourth.metric("Цель сохранена", _badge(summary.get("goal_preserved")))
    st.caption(
        f"Ограничения сохранены: {_badge(summary.get('constraints_preserved'))} · "
        f"сценариев: {summary.get('scenarios', 0)}"
    )
    for scenario in result.get("scenarios") or []:
        st.markdown(f"### {scenario.get('title')}")
        left, right, third = st.columns(3)
        left.metric("Оригинал", f"{scenario.get('original_hits')}/{scenario.get('checked')}")
        right.metric("Восстановлено", f"{scenario.get('restored_hits')}/{scenario.get('checked')}")
        third.metric("Источники", scenario.get("sources_present"))
        st.caption(
            f"Сообщений: {scenario.get('messages')} · "
            f"цель сохранена: {_badge(scenario.get('goal_preserved'))} · "
            f"ограничения: {_badge(scenario.get('constraints_preserved'))}"
        )
        rows = []
        for turn in scenario.get("turns") or []:
            rows.append(
                {
                    "№": turn.get("index"),
                    "Реплика": (turn.get("message") or "")[:65],
                    "Неполная": "да" if turn.get("incomplete") else "—",
                    "Поиск: оригинал": _badge(turn.get("original_hit")),
                    "Поиск: восстановлено": _badge(turn.get("restored_hit")),
                    "Источников": len(turn.get("sources") or []),
                }
            )
        st.dataframe(rows, use_container_width=True, hide_index=True)
        with st.expander("Транскрипт сценария"):
            for turn in scenario.get("turns") or []:
                st.markdown(
                    f"**{turn.get('index')}. {turn.get('message')}** "
                    f"· источников: {len(turn.get('sources') or [])}"
                )
                if turn.get("incomplete"):
                    st.caption(f"Восстановлено: {turn.get('restored_query', '')[:700]}")
                st.markdown(turn.get("answer") or "_(пусто)_")


def _render_rules() -> None:
    st.markdown(
        "**История** хранится в SQLite по `session_id`: каждый вопрос и ответ "
        "доступны при следующем обращении.\n\n"
        "**Восстановление вопроса** срабатывает для коротких реплик с «это», "
        "«она», «так же», «туда» и похожими связками. В поисковый запрос "
        "добавляются цель задачи, последние реплики и разделы последних "
        "источников; исходная фраза остаётся в интерфейсе отдельно.\n\n"
        "**Память задачи** хранит цель, ограничения и список уточнений. Цель "
        "не перезаписывается ответом и проверяется после 15-й реплики.\n\n"
        "**Источники** возвращаются для каждого ответа, который опирается на "
        "найденные фрагменты; отказ «не знаю» показывается без источников."
    )


def render() -> None:
    st.markdown("## Урок 25. Мини-чат с RAG и памятью")
    st.caption(
        "История диалога, RAG на каждом вопросе и восстановление неполных "
        "вопросов перед поиском. В конце — два длинных сценария и сравнение выдачи."
    )
    status = _request("GET", "/api/index/status")
    if status.get("_error"):
        st.error(status["_error"])
        if st.button("Пересобрать индексы", key="l25_rebuild_retry"):
            rebuilt = _request("POST", "/api/index/build")
            if rebuilt.get("_error"):
                st.error(rebuilt["_error"])
            else:
                st.rerun()
        return
    _render_status(status)
    if not (status.get("provider") or {}).get("configured"):
        st.warning(
            "LLM не настроен: добавьте ключ в `Lesson 25/app/config/secrets.properties` "
            "и перезапустите API."
        )
    if st.button("Пересобрать индексы", key="l25_rebuild"):
        with st.spinner("Пересобираю индексы…"):
            rebuilt = _request("POST", "/api/index/build")
        if rebuilt.get("_error"):
            st.error(rebuilt["_error"])
        else:
            st.success("Индексы пересобраны.")
            st.rerun()
    _render_new_session()

    views = ["Чат", "Сценарии", "Правила"]
    view = st.radio(
        "Раздел",
        views,
        horizontal=True,
        key="l25_view",
        label_visibility="collapsed",
    )
    st.markdown(
        """
        <style>
        .st-key-l25_view [role="radiogroup"] {
            gap: .45rem;
            border-bottom: 1px solid rgba(128,128,128,.22);
            padding-bottom: .25rem;
            margin-bottom: .7rem;
        }
        .st-key-l25_view label { padding: .22rem .15rem !important; opacity: .58; }
        .st-key-l25_view label:has(input:checked) {
            opacity: 1; font-weight: 650; border-bottom: 2px solid #ffb268;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    if view == views[0]:
        _render_chat(status)
    elif view == views[1]:
        _render_scenarios(status)
    else:
        _render_rules()
