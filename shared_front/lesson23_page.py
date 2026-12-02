"""Урок 23: реранкинг, фильтрация, BM25 и переформулировка запроса."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API = os.getenv("LESSON_23_API_BASE_URL", "http://localhost:8023").rstrip("/")
TIMEOUT = httpx.Timeout(600.0, connect=10.0)
SHORT_VARIANTS = {
    "vector": "Вектор",
    "vector_filter": "Вектор+фильтр",
    "hybrid": "Вектор+BM25",
    "rewrite": "Rewrite",
    "fixed": "Fixed",
}


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.request(method, f"{API}{path}", **kwargs)
    except httpx.HTTPError as exc:
        return {"_error": f"API урока 23 недоступен: {exc}"}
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
    fixed = index.get("fixed") or {}
    structure = index.get("structure") or {}
    provider = data.get("provider") or {}
    first, second, third, fourth = st.columns(4)
    first.metric("Документов", corpus.get("documents", 0))
    second.metric("Fixed-чанков", fixed.get("chunks", 0))
    third.metric("Structure-чанков", structure.get("chunks", 0))
    fourth.metric("LLM", "готов" if provider.get("configured") else "нет ключа")
    st.caption(
        f"{provider.get('provider', '—')} · `{provider.get('model', '—')}` · "
        f"fixed в поиске: {fixed.get('searchable_chunks', 0)}, "
        f"structure в поиске: {structure.get('searchable_chunks', 0)}"
    )
    for item in corpus.get("source_urls") or []:
        if item.get("url"):
            st.markdown(f"- [{item.get('source')}]({item.get('url')})")


def _render_rewrite(rewrite: dict[str, Any] | None) -> None:
    if not rewrite:
        return
    st.markdown("#### Переформулировка запроса")
    st.markdown(f"**Было:** {rewrite.get('original')}")
    st.markdown(f"**Стало:** {rewrite.get('rewritten')}")
    st.caption(
        f"Изменён: {'да' if rewrite.get('changed') else 'нет'} · "
        f"токены: {(rewrite.get('usage') or {}).get('total_tokens', 0)}"
    )
    if rewrite.get("error"):
        st.warning(f"Rewrite не сработал, использован исходный вопрос: {rewrite['error']}")
    elif rewrite.get("fallback_reason"):
        st.warning(f"Rewrite отброшен: {rewrite['fallback_reason']}; использован исходный вопрос.")


def _render_results(item: dict[str, Any]) -> None:
    retrieval = item.get("retrieval") or {}
    results = item.get("results") or []
    if retrieval.get("expected_source"):
        st.markdown(
            f"**Поиск:** {_badge(retrieval.get('hit'))} · ожидаемый документ "
            f"`{retrieval.get('expected_source')}` · место: {retrieval.get('rank') or '—'} · "
            f"раздел: {_badge(retrieval.get('section_matches'))} · "
            f"мусорных чанков: **{retrieval.get('junk', 0)}**"
        )
    st.caption(
        f"Кандидатов до фильтра: {item.get('candidates_before', 0)} · "
        f"после фильтра: {item.get('candidates_after', 0)} · "
        f"в контексте: {len(results)} чанков, {item.get('context_chars', 0)} символов."
    )
    with st.expander("Показать найденные чанки и их оценки"):
        for number, chunk in enumerate(results, start=1):
            st.markdown(
                f"**{number}. {chunk.get('section') or chunk.get('title')}** · "
                f"`{chunk.get('source')}` · `{chunk.get('chunk_id')}`"
            )
            st.caption(
                f"combined: {chunk.get('combined_score')} · "
                f"vector: {chunk.get('vector_score')} · "
                f"BM25: {chunk.get('lexical_score')} · "
                f"размер: {chunk.get('size')}"
            )
            st.caption((chunk.get("text") or "")[:700])


def _controls(key: str) -> tuple[int, int, float]:
    defaults = (st.session_state.get("l23_defaults") or {})
    candidate_k = st.slider(
        "Кандидатов до фильтрации",
        1,
        30,
        int(defaults.get("candidate_k", 12)),
        key=f"{key}_candidate",
    )
    top_k = st.slider(
        "Чанков после фильтрации",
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
        help="Ниже порога кандидат отбрасывается. Порог применяется к combined score.",
    )
    if candidate_k < top_k:
        st.warning(
            "Кандидатов до фильтрации должно быть не меньше, чем чанков после: "
            "увеличьте первый ползунок."
        )
    return candidate_k, top_k, threshold


def _variant_options(status: dict[str, Any]) -> list[tuple[str, str]]:
    variants = (status.get("index") or {}).get("variants") or []
    return [(item.get("id"), item.get("label")) for item in variants]


def _render_question_tab(status: dict[str, Any]) -> None:
    questions = _request("GET", "/api/questions")
    if isinstance(questions, dict) and questions.get("_error"):
        st.error(questions["_error"])
        return
    items = questions.get("questions") or []
    options = ["— свой вопрос —"] + [
        f"{item.get('id')}. {item.get('question')}" for item in items
    ]
    selected = st.selectbox("Контрольный вопрос", options, key="l23_question_select")
    control_id = None
    if selected != "— свой вопрос —":
        control_id = int(selected.split(".", 1)[0])
        control = next((item for item in items if item.get("id") == control_id), None)
        if control:
            st.caption(
                f"Ожидание: {control.get('expected')} · источник: `{control.get('source')}`"
            )
    custom = st.text_input(
        "Свой вопрос",
        placeholder="Например: что означает MTTR в DORA?",
        key="l23_custom_question",
    )
    variants = _variant_options(status)
    if not variants:
        st.error("В статусе API нет вариантов поиска.")
        return
    labels = {item[0]: item[1] for item in variants}
    variant_id = st.selectbox(
        "Вариант поиска",
        [item[0] for item in variants],
        format_func=lambda value: labels.get(value, value),
        index=min(2, len(variants) - 1),
        key="l23_variant",
    )
    candidate_k, top_k, threshold = _controls("l23_ask")
    if st.button("Найти и ответить", type="primary", key="l23_ask_button"):
        payload: dict[str, Any] = {
            "variant": variant_id,
            "candidate_k": candidate_k,
            "top_k": top_k,
            "threshold": threshold,
        }
        if control_id:
            payload["question_id"] = control_id
        elif custom.strip():
            payload["question"] = custom.strip()
        else:
            st.warning("Выберите контрольный вопрос или введите свой.")
            return
        with st.spinner("Ищу кандидатов, фильтрую и спрашиваю модель…"):
            result = _request("POST", "/api/ask", json=payload)
        st.session_state["l23_answer"] = result
    result = st.session_state.get("l23_answer")
    if not isinstance(result, dict):
        return
    if result.get("_error"):
        st.error(result["_error"])
        return
    st.markdown(f"### {result.get('question')}")
    st.caption(f"Вариант: **{result.get('label')}** · индекс: `{result.get('strategy')}`")
    if result.get("expected"):
        st.info(f"Ожидание: {result['expected']}")
    _render_rewrite(result.get("rewrite"))
    answer = result.get("answer") or {}
    st.markdown("#### Ответ RAG")
    if answer.get("error"):
        st.error(answer["error"])
    else:
        st.markdown(answer.get("answer") or "_(пустой ответ)_")
        st.caption(
            f"{_badge(answer.get('correct'))} проверка · "
            f"{(answer.get('usage') or {}).get('total_tokens', 0)} токенов · "
            f"{answer.get('elapsed_ms', 0)} мс"
        )
        if answer.get("matched_terms"):
            st.caption("Найдены термины: " + ", ".join(answer["matched_terms"]))
        elif answer.get("missing_terms"):
            st.caption("Не найдены термины: " + ", ".join(answer["missing_terms"]))
    _render_results(result)


def _render_summary(data: dict[str, Any]) -> None:
    variants = data.get("variants") or []
    best = max(
        variants,
        key=lambda item: (
            int(item.get("retrieval_hits") or 0),
            int(item.get("rag_correct") or 0),
            -float(item.get("junk_avg") or 0),
        ),
        default=None,
    )
    if best:
        st.success(
            f"Лучший по попаданиям и ответам: **{best.get('label')}** — "
            f"{best.get('retrieval_hits')}/10 чанков, {best.get('rag_correct')}/10 ответов, "
            f"мусор в среднем {best.get('junk_avg')}."
        )
    rows = []
    for item in variants:
        rows.append(
            {
                "Вариант": item.get("label"),
                "Чанк найден": f"{item.get('retrieval_hits', 0)}/10",
                "RAG верно": f"{item.get('rag_correct', 0)}/10",
                "Мусор в среднем": item.get("junk_avg", 0),
                "Мусор всего": item.get("junk_chunks", 0),
                "Контекст, символов": item.get("context_chars_avg", 0),
                "Токены": item.get("tokens", 0),
                "Ошибки LLM": item.get("llm_errors", 0),
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)

    st.markdown("#### Сравнение по 10 вопросам")
    matrix = []
    variant_labels = [item.get("variant") for item in variants]
    label_by_id = {item.get("variant"): item.get("label") for item in variants}
    for question in data.get("questions") or []:
        row: dict[str, Any] = {
            "№": question.get("id"),
            "Вопрос": (question.get("question") or "")[:70],
        }
        for variant_id in variant_labels:
            item = (question.get("variants") or {}).get(variant_id) or {}
            retrieval = item.get("retrieval") or {}
            answer = item.get("answer") or {}
            row[SHORT_VARIANTS.get(variant_id, str(variant_id))] = (
                f"{_badge(retrieval.get('hit'))} / {answer.get('correct') and '✅' or '❌'} "
                f"/ мусор {retrieval.get('junk', 0)}"
            )
        matrix.append(row)
    st.dataframe(matrix, use_container_width=True, hide_index=True)
    st.caption("Формат: поиск / ответ / мусорные чанки в контексте.")

    chunking = data.get("chunking") or {}
    fixed = (chunking.get("fixed") or {})
    structure = (chunking.get("structure") or {})
    st.markdown("#### Обе версии индекса из Дня 21")
    first, second, third = st.columns(3)
    first.metric("Fixed чанков", fixed.get("chunks", 0))
    second.metric("Structure чанков", structure.get("chunks", 0))
    third.metric("Победитель", chunking.get("winner") or "—")
    st.caption(chunking.get("reason") or "")
    stats = (chunking.get("comparison") or {}).get("strategies") or {}
    stat_rows = []
    for name, values in stats.items():
        stat_rows.append(
            {
                "Стратегия": name,
                "Чанков": values.get("chunks"),
                "Средний размер": values.get("size_avg"),
                "Разрывы предложений": values.get("sentence_breaks"),
                "Разрывы таблиц/списков": values.get("table_list_breaks"),
                "Без заголовка": values.get("contextless"),
            }
        )
    st.dataframe(stat_rows, use_container_width=True, hide_index=True)

    with st.expander("Переформулировка всех вопросов"):
        for item in data.get("rewrites") or []:
            st.markdown(
                f"**{item.get('id')}. {item.get('original')}**  \n"
                f"→ {item.get('rewritten')}"
            )
            if item.get("error"):
                st.caption(f"Ошибка: {item['error']}")


def _render_evaluation_tab(status: dict[str, Any]) -> None:
    st.markdown(
        "Прогон **10 вопросов × 5 вариантов**: только вектор, вектор + фильтр/реранк, "
        "вектор + BM25, гибрид + rewrite и fixed-индекс. В таблице отдельно показаны "
        "попадание чанка, мусор в контексте и правильность ответа."
    )
    candidate_k, top_k, threshold = _controls("l23_eval")
    if st.button("Прогнать 10 вопросов × 5 вариантов", type="primary", key="l23_evaluate"):
        with st.spinner("10 переформулировок и 50 ответов модели… Это может занять пару минут."):
            result = _request(
                "POST",
                "/api/evaluate",
                json={
                    "candidate_k": candidate_k,
                    "top_k": top_k,
                    "threshold": threshold,
                },
            )
        st.session_state["l23_evaluation"] = result
    result = st.session_state.get("l23_evaluation")
    if isinstance(result, dict):
        if result.get("_error"):
            st.error(result["_error"])
        else:
            _render_summary(result)


def _render_help() -> None:
    st.markdown(
        "**Кандидаты до фильтрации** — сколько чанков достаёт каждый поисковик. "
        "**После фильтрации** — сколько остаётся в контексте после порога и top-k.\n\n"
        "**Порог релевантности** применяется к combined score: 55% cosine, 30% BM25 "
        "и 15% пересечения слов. Точные идентификаторы с цифрами получают небольшой бонус.\n\n"
        "**Мусорный чанк** — чанк в финальном контексте, который не из ожидаемого документа "
        "или не содержит минимального набора ключевых терминов вопроса. Это метрика качества "
        "контекста, а не оценка самой модели.\n\n"
        "**Переформулировка** сохраняет точные имена, коды и версии; поиск идёт по "
        "переформулированному запросу, а ответ — по исходному вопросу."
    )


def render() -> None:
    st.markdown("## Урок 23. Реранкинг и фильтрация")
    st.caption(
        "Векторный поиск + BM25 + порог релевантности + переформулировка запроса. "
        "Сравниваем четыре стратегии и обе версии индекса из Дня 21."
    )
    status = _request("GET", "/api/index/status")
    if isinstance(status, dict) and status.get("_error"):
        st.error(status["_error"])
        st.info(
            "Индекс не готов. Можно попробовать пересобрать его без перезапуска "
            "всего стека."
        )
        if st.button("Пересобрать индексы", key="l23_rebuild_retry"):
            with st.spinner("Пересобираю fixed и structure…"):
                rebuilt = _request("POST", "/api/index/build")
            if isinstance(rebuilt, dict) and rebuilt.get("_error"):
                st.error(rebuilt["_error"])
            else:
                st.success("Индексы пересобраны.")
                st.rerun()
        return
    if not isinstance(status, dict):
        st.error("API вернул неожиданный ответ.")
        return
    _render_status(status)
    defaults = (status.get("index") or {}).get("defaults") or {}
    st.session_state["l23_defaults"] = defaults
    if not (status.get("provider") or {}).get("configured"):
        st.warning(
            "LLM не настроен: добавьте ключ в `Lesson 23/app/config/secrets.properties` "
            "и перезапустите API."
        )
    if st.button("Пересобрать оба индекса", key="l23_rebuild"):
        with st.spinner("Нарезаем корпус и считаем эмбеддинги для fixed и structure…"):
            result = _request("POST", "/api/index/build")
        if isinstance(result, dict) and result.get("_error"):
            st.error(result["_error"])
        else:
            st.success("Оба индекса пересобраны.")
            st.rerun()

    tabs = ["Вопрос", "Сравнение 10 вопросов", "Как считается мусор"]
    # st.tabs не сохраняет выбранную вкладку между rerun-ами Streamlit,
    # поэтому после запуска поиска страница прыгала на первую вкладку.
    view = st.radio(
        "Раздел",
        tabs,
        horizontal=True,
        key="l23_view",
        label_visibility="collapsed",
    )
    st.markdown(
        """
        <style>
        .st-key-l23_view [role="radiogroup"] {
            gap: .45rem;
            border-bottom: 1px solid rgba(128,128,128,.22);
            padding-bottom: .25rem;
            margin-bottom: .7rem;
        }
        .st-key-l23_view label {
            padding: .22rem .15rem !important;
            opacity: .58;
        }
        .st-key-l23_view label:has(input:checked) {
            opacity: 1;
            font-weight: 650;
            border-bottom: 2px solid #ffb268;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    if view == tabs[0]:
        _render_question_tab(status)
    elif view == tabs[1]:
        _render_evaluation_tab(status)
    else:
        _render_help()
