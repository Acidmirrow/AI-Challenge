"""Урок 22: первый RAG-запрос и сравнение с ответом без RAG."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API = os.getenv("LESSON_22_API_BASE_URL", "http://localhost:8022").rstrip("/")
TIMEOUT = httpx.Timeout(240.0, connect=10.0)
VERDICTS = {
    "ok": "✅ ответ верный",
    "retrieval_miss": "🔎 промах поиска",
    "generation_miss": "🧠 промах генерации",
    "llm_error": "⚠️ ошибка LLM",
}


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.request(method, f"{API}{path}", **kwargs)
    except httpx.HTTPError as exc:
        return {"_error": f"API урока 22 недоступен: {exc}"}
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


def _render_status(data: dict[str, Any]) -> None:
    index = data.get("index") or {}
    corpus = index.get("corpus") or {}
    provider = data.get("provider") or {}
    first, second, third, fourth = st.columns(4)
    first.metric("Документов", corpus.get("documents", 0))
    second.metric("Чанков", index.get("chunks", 0))
    third.metric("Контрольных вопросов", 10)
    fourth.metric("LLM", "готов" if provider.get("configured") else "нет ключа")
    st.caption(
        f"{provider.get('provider', '—')} · `{provider.get('model', '—')}` · "
        f"источники: {', '.join(corpus.get('sources') or []) or '—'}"
    )
    for item in corpus.get("source_urls") or []:
        if item.get("url"):
            st.markdown(f"- [{item.get('source')}]({item.get('url')})")


def _badge(value: bool | None) -> str:
    if value is None:
        return "—"
    return "✅" if value else "❌"


def _render_mode_answer(title: str, item: dict[str, Any] | None) -> None:
    st.markdown(f"#### {title}")
    if not item:
        st.info("Режим не запускался.")
        return
    if item.get("error"):
        st.error(item["error"])
        return
    st.markdown(item.get("answer") or "_(пустой ответ)_")
    st.caption(
        f"{_badge(item.get('correct'))} проверка · {item.get('elapsed_ms', 0)} мс · "
        f"токены: {(item.get('usage') or {}).get('total_tokens', 0)}"
    )
    if item.get("matched_terms"):
        st.caption("Найдены термины: " + ", ".join(item["matched_terms"]))
    elif item.get("missing_terms"):
        st.caption("Не найдены термины: " + ", ".join(item["missing_terms"]))


def _render_retrieval(item: dict[str, Any]) -> None:
    retrieval = item.get("retrieval") or {}
    results = item.get("results") or []
    if retrieval.get("expected_source"):
        st.markdown(
            f"**Поиск:** {_badge(retrieval.get('hit'))} · ожидаемый документ "
            f"`{retrieval.get('expected_source')}` · место: {retrieval.get('rank') or '—'}"
        )
    st.caption(f"В контекст передано {len(results)} чанков, {item.get('context_chars', 0)} символов.")
    with st.expander("Показать найденные чанки"):
        for number, chunk in enumerate(results, start=1):
            st.markdown(
                f"**{number}. {chunk.get('score')}** · `{chunk.get('source')}` · "
                f"{chunk.get('section')} · `{chunk.get('chunk_id')}`"
            )
            st.caption((chunk.get("text") or "")[:700])


def _render_question_tab() -> None:
    questions = _request("GET", "/api/questions")
    if isinstance(questions, dict) and questions.get("_error"):
        st.error(questions["_error"])
        return
    items = questions.get("questions") or []
    options = ["— свой вопрос —"] + [
        f"{item.get('id')}. {item.get('question')}" for item in items
    ]
    selected = st.selectbox("Контрольный вопрос", options, key="l22_question_select")
    control_id = None
    if selected != "— свой вопрос —":
        control_id = int(selected.split(".", 1)[0])
        control = next((item for item in items if item.get("id") == control_id), None)
        if control:
            st.caption(
                f"Ожидание: {control.get('expected')} · источник: `{control.get('source')}`"
            )
    custom = st.text_input(
        "Свой вопрос (если выбран вариант «свой вопрос»)",
        placeholder="Например: что такое петля намерения?",
        key="l22_custom_question",
    )
    top_k = st.slider("Сколько чанков передать в контекст", 1, 10, 5, key="l22_top_k")
    if st.button("Запустить оба режима", type="primary", key="l22_ask"):
        payload: dict[str, Any] = {"top_k": top_k, "mode": "both"}
        if control_id:
            payload["question_id"] = control_id
        elif custom.strip():
            payload["question"] = custom.strip()
        else:
            st.warning("Выберите контрольный вопрос или введите свой.")
            return
        with st.spinner("Ищу чанки и спрашиваю модель дважды…"):
            result = _request("POST", "/api/ask", json=payload)
        st.session_state["l22_answer"] = result
    result = st.session_state.get("l22_answer")
    if not isinstance(result, dict):
        return
    if result.get("_error"):
        st.error(result["_error"])
        return
    st.markdown(f"### {result.get('question')}")
    if result.get("expected"):
        st.info(f"Ожидание: {result['expected']}")
    left, right = st.columns(2)
    with left:
        _render_mode_answer("Без RAG", result.get("no_rag"))
    with right:
        _render_mode_answer("С RAG", result.get("rag"))
    _render_retrieval(result)


def _render_evaluation(data: dict[str, Any]) -> None:
    summary = data.get("summary") or {}
    first, second, third, fourth = st.columns(4)
    first.metric("RAG верно", f"{summary.get('rag_correct', 0)} / {data.get('total', 10)}")
    second.metric("Без RAG верно", f"{summary.get('no_rag_correct', 0)} / {data.get('total', 10)}")
    third.metric("Промахи поиска", summary.get("retrieval_misses", 0))
    fourth.metric("Промахи генерации", summary.get("generation_misses", 0))
    st.caption(
        f"RAG-only: {summary.get('rag_only', 0)} · no-RAG-only: {summary.get('no_rag_only', 0)} · "
        f"оба верно: {summary.get('both_correct', 0)} · ошибок LLM: {summary.get('llm_errors', 0)}"
    )
    rows = []
    for item in data.get("questions") or []:
        rows.append(
            {
                "№": item.get("id"),
                "Вопрос": (item.get("question") or "")[:70],
                "Документ": item.get("expected_source"),
                "Поиск": _badge((item.get("retrieval") or {}).get("hit")),
                "RAG": _badge((item.get("rag") or {}).get("correct")),
                "Без RAG": _badge((item.get("no_rag") or {}).get("correct")),
                "Вердикт": VERDICTS.get(item.get("verdict"), item.get("verdict")),
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)

    misses = [item for item in data.get("questions") or [] if item.get("verdict") == "retrieval_miss"]
    generation = [
        item for item in data.get("questions") or [] if item.get("verdict") == "generation_miss"
    ]
    with st.expander(f"Промахи поиска · {len(misses)}"):
        for item in misses:
            st.markdown(
                f"**{item.get('id')}. {item.get('question')}** · ожидался "
                f"`{item.get('expected_source')}` / {item.get('expected_section')}"
            )
            st.caption(f"Поиск вернул: {[chunk.get('source') for chunk in (item.get('results') or [])]}")
    with st.expander(f"Промахи генерации · {len(generation)}"):
        for item in generation:
            st.markdown(f"**{item.get('id')}. {item.get('question')}**")
            st.caption(f"RAG-ответ: {(item.get('rag') or {}).get('answer', '')[:500]}")
            st.caption(f"Ожидание: {item.get('expected')}")
    with st.expander("Все ответы и ожидания"):
        for item in data.get("questions") or []:
            st.markdown(f"**{item.get('id')}. {item.get('question')}** · {VERDICTS.get(item.get('verdict'), '')}")
            st.caption(f"Ожидание: {item.get('expected')}")
            st.markdown(f"RAG: {(item.get('rag') or {}).get('answer') or '—'}")
            st.markdown(f"Без RAG: {(item.get('no_rag') or {}).get('answer') or '—'}")


def _render_evaluation_tab() -> None:
    st.markdown(
        "10 вопросов проверяют и **поиск** (попал ли ожидаемый чанк в top-k), "
        "и **генерацию** (содержит ли ответ ключевые факты)."
    )
    top_k = st.slider("Top-k для всех вопросов", 1, 10, 5, key="l22_eval_top_k")
    if st.button("Прогнать 10 вопросов", type="primary", key="l22_evaluate"):
        with st.spinner("20 ответов модели: RAG и без RAG по каждому вопросу…"):
            result = _request("POST", "/api/evaluate", json={"top_k": top_k})
        st.session_state["l22_evaluation"] = result
    result = st.session_state.get("l22_evaluation")
    if isinstance(result, dict):
        if result.get("_error"):
            st.error(result["_error"])
        else:
            _render_evaluation(result)


def render() -> None:
    st.markdown("## Урок 22. Первый RAG-запрос")
    st.caption(
        "Вопрос → поиск релевантных чанков → контекст + вопрос → LLM. "
        "Сравниваем ответ с RAG и без RAG и разделяем ошибки на промах поиска и промах генерации."
    )
    status = _request("GET", "/api/index/status")
    if isinstance(status, dict) and status.get("_error"):
        st.error(status["_error"])
        return
    if not isinstance(status, dict):
        st.error("API вернул неожиданный ответ.")
        return
    _render_status(status)
    if not (status.get("provider") or {}).get("configured"):
        st.warning(
            "LLM не настроен: добавьте ключ в `Lesson 22/app/config/secrets.properties` "
            "и перезапустите API."
        )
    if st.button("Пересобрать индекс", key="l22_rebuild"):
        with st.spinner("Нарезаем корпус и считаем эмбеддинги…"):
            result = _request("POST", "/api/index/build")
        if isinstance(result, dict) and result.get("_error"):
            st.error(result["_error"])
        else:
            st.success("Индекс пересобран.")
            st.rerun()

    tabs = st.tabs(["Вопрос", "10 контрольных вопросов", "Как считается ошибка"])
    with tabs[0]:
        _render_question_tab()
    with tabs[1]:
        _render_evaluation_tab()
    with tabs[2]:
        st.markdown(
            "**Промах поиска** — в top-k нет чанка из ожидаемого документа, "
            "содержащего ключевые термины вопроса.\n\n"
            "**Промах генерации** — нужный чанк найден, но ответ не содержит "
            "достаточно ожидаемых терминов.\n\n"
            "Проверка детерминированная: для каждого вопроса задан набор терминов "
            "и минимальное число совпадений. Это позволяет воспроизводимо сравнивать "
            "режимы, хотя и не заменяет экспертную оценку."
        )
