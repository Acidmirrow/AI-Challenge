"""Страница урока 28: локальный RAG и сравнение с облачной моделью."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API_BASE = os.getenv("LESSON_28_API_BASE_URL", "http://localhost:8028").rstrip("/")
TIMEOUT = httpx.Timeout(1800.0, connect=10.0)

# R-022: убираем «призраки» предыдущего рендера во время Streamlit rerun.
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
        return {"_error": f"API недоступен: {exc}"}
    try:
        payload = response.json()
    except ValueError:
        body = (response.text or "").strip()[:300]
        return {
            "_error": f"HTTP {response.status_code}: "
            f"{body or 'пустой ответ API'}"
        }
    if response.status_code >= 400:
        detail = payload.get("detail") if isinstance(payload, dict) else None
        return {"_error": str(detail or f"HTTP {response.status_code}")}
    return payload if isinstance(payload, dict) else {"data": payload}


def _pct(value: int, total: int) -> str:
    return f"{value}/{total}" if total else "—"


def _render_status() -> dict[str, Any]:
    health = _request("GET", "/api/health")
    if health.get("_error"):
        st.error(health["_error"])
        return {}
    local = health.get("local") or {}
    cloud = health.get("cloud") or {}
    st.markdown("### Состояние контура")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Индекс", f"{health.get('chunks', {}).get('structure', 0)} чанков")
    c2.metric(
        "Локальная модель",
        local.get("selected_model") or local.get("model") or "—",
        "online" if local.get("reachable") else "offline",
    )
    c3.metric("Контекст", f"{health.get('context_limit', 0)} токенов")
    c4.metric("Облачный baseline", "готов" if cloud.get("configured") else "нет ключа")
    st.caption(
        f"Локально: `{local.get('base_url', '')}` · retrieval и генерация без облака. "
        f"Облако: `{cloud.get('provider', '')}` / `{cloud.get('model', '')}`."
    )
    return health


def _start_job(backend: str, *, reuse_local: bool = True) -> None:
    payload: dict[str, Any] = {"backend": backend, "save": True}
    if backend == "compare":
        payload["reuse_local"] = reuse_local
    result = _request(
        "POST",
        "/api/evaluate/jobs",
        json=payload,
    )
    if result.get("_error"):
        st.error(result["_error"])
        return
    job = result.get("job") or {}
    job_id = job.get("job_id")
    if not job_id:
        st.error("API не вернул идентификатор задания.")
        return
    st.session_state["l28_job_id"] = job_id
    st.rerun()


@st.fragment(run_every="1s")
def _render_job() -> None:
    job_id = st.session_state.get("l28_job_id")
    if not job_id:
        return
    result = _request("GET", f"/api/evaluate/jobs/{job_id}")
    if result.get("_error"):
        st.session_state.pop("l28_job_id", None)
        st.error(result["_error"])
        return
    job = result.get("job") or {}
    status = str(job.get("status") or "running")
    total = int(job.get("total") or 0)
    completed = int(job.get("completed") or 0)
    percent = float(job.get("percent") or 0)
    stage = str(job.get("stage") or "Выполняется")
    st.progress(min(max(percent / 100, 0.0), 1.0), text=f"{stage} · {completed}/{total} · {percent:.0f}%")
    if status == "running":
        return
    st.session_state.pop("l28_job_id", None)
    if status == "error":
        st.error(job.get("error") or "Прогон завершился ошибкой.")
        st.rerun()
        return
    if status == "cancelled":
        st.warning("Прогон остановлен.")
        st.rerun()
        return
    payload = job.get("result")
    if not payload:
        st.error("Прогон завершён, но результат не получен.")
        st.rerun()
        return
    st.session_state["l28_result"] = payload
    if job.get("save_error"):
        st.warning(job["save_error"])
    st.success("Прогон завершён.")
    st.rerun()



def _summary_row(run: dict[str, Any]) -> dict[str, Any]:
    s = run.get("summary") or {}
    return {
        "Контур": "Локальная" if s.get("backend") == "local" else "Облако",
        "Контекст": s.get("strategy_label") or s.get("strategy"),
        "Верных": _pct(int(s.get("correct") or 0), int(s.get("control_questions") or 10)),
        "Ловушки: отказ": _pct(int(s.get("refused_traps") or 0), int(s.get("trap_questions") or 5)),
        "Сочинено на ловушках": int(s.get("fabricated_traps") or 0),
        "Формат валиден": _pct(int(s.get("format_valid") or 0), int(s.get("questions") or 15)),
        "Ретраи": int(s.get("retries") or 0),
        "Вопросов с ретраем": int(s.get("questions_with_retry") or 0),
        "Контекст влез": _pct(int(s.get("context_fits") or 0), int(s.get("questions") or 15)),
        "Среднее, мс": int(s.get("avg_elapsed_ms") or 0),
    }


def _render_results(result: dict[str, Any]) -> None:
    runs = list(result.get("local_runs") or [])
    if result.get("cloud_run"):
        runs.append(result["cloud_run"])
    if not runs:
        st.info("Результатов пока нет. Запустите прогон выше.")
        return
    st.markdown("### Сравнение контуров")
    st.dataframe([_summary_row(run) for run in runs], use_container_width=True, hide_index=True)
    st.caption(
        "«Верных» — ответ совпал с эталонными терминами и опирается на контекст. "
        "«Формат валиден» — JSON-схема, источники и дословные цитаты прошли проверку. "
        "«Ретраи» — повторные запросы после нарушения схемы."
    )
    for run in runs:
        summary = run.get("summary") or {}
        label = f"{summary.get('backend')} · {summary.get('strategy_label')}"
        with st.expander(label):
            rows = run.get("rows") or []
            st.dataframe(
                [
                    {
                        "№": row.get("id"),
                        "Тип": "ловушка" if row.get("kind") == "trap" else "контроль",
                        "Вопрос": row.get("question"),
                        "Ответ": (row.get("answer") or "")[:220],
                        "Источники": len(row.get("sources") or []),
                        "Цитаты проверены": row.get("quotes_verified"),
                        "Формат": "ok" if row.get("format_valid") else "ошибка",
                        "Ретраи": row.get("retries"),
                        "Контекст": f"{row.get('context_estimated_tokens')} ток. "
                        f"({'ok' if row.get('fits') else 'overflow'})",
                    }
                    for row in rows
                ],
                use_container_width=True,
                hide_index=True,
            )
            with st.expander("Ошибки формата и детали"):
                for row in rows:
                    if row.get("format_error") or row.get("error"):
                        st.write(
                            f"**{row.get('id')}.** {row.get('format_error') or row.get('error')}"
                        )


def _render_questions(health: dict[str, Any]) -> None:
    data = _request("GET", "/api/questions")
    if data.get("_error"):
        st.error(data["_error"])
        return
    questions = data.get("questions") or []
    st.dataframe(
        [
            {
                "№": q.get("id"),
                "Тип": "ловушка" if q.get("kind") == "trap" else "контроль",
                "Вопрос": q.get("question"),
                "Ожидаемый источник": q.get("source") or "—",
            }
            for q in questions
        ],
        use_container_width=True,
        hide_index=True,
    )
    st.caption(
        f"Всего 15 вопросов: {health.get('questions', 15)}. "
        "Контрольные проверяют факты, ловушки — отсутствие ответа в корпусе."
    )


def _render_context(result: dict[str, Any] | None) -> None:
    st.markdown("### Три стратегии контекста")
    st.markdown(
        "| Стратегия | Что делаем | Что проверяем |\n"
        "|---|---|---|\n"
        "| Полный top-5 | Все пять найденных чанков | Влезает ли RAG в 8192 токена |\n"
        "| Сжатый top-5 | Обрезаем каждый чанк до 700 символов | Теряем ли факт вместе с хвостом чанка |\n"
        "| Меньше чанков: top-2 | Оставляем два лучших чанка | Сколько верных ответов теряется из-за урезанного контекста |"
    )
    if not result:
        st.info("Запустите прогон, чтобы увидеть фактические размеры контекста.")
        return
    rows = []
    for run in result.get("local_runs") or []:
        s = run.get("summary") or {}
        rows.append(
            {
                "Стратегия": s.get("strategy_label"),
                "Верных": _pct(int(s.get("correct") or 0), 10),
                "Контекст влез": _pct(int(s.get("context_fits") or 0), 15),
                "Переполнений": int(s.get("context_overflow") or 0),
                "Средний контекст, ток.": round(
                    sum(int(row.get("context_estimated_tokens") or 0) for row in run.get("rows") or [])
                    / max(1, len(run.get("rows") or [])),
                    1,
                ),
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.info(
        "Вывод: если сжатие и top-2 не уменьшают число верных ответов, локальной "
        "модели достаточно; если теряются факты — узкое место не модель, а бюджет контекста."
    )


def _render_rules() -> None:
    st.markdown(
        "### Что важно в локальном RAG\n\n"
        "1. **Retrieval локальный**: индекс строится из корпуса, эмбеддинги и BM25 "
        "считаются в контейнере урока, сеть не нужна.\n"
        "2. **Генерация локальная**: Qwen3.5-4B в LM Studio, native endpoint с "
        "`reasoning: off`.\n"
        "3. **Строгая схема**: модель обязана вернуть JSON `answer/sources/quotes`; "
        "сервер проверяет `source_id` и дословность цитат.\n"
        "4. **Ретрай не бесконечный**: максимум 2 повтора на вопрос; считаем, "
        "сколько вопросов потребовали повтор.\n"
        "5. **«Не знаю» — валидный ответ**: на ловушках пустые sources/quotes "
        "лучше сочинённого факта.\n"
        "6. **Контекст — ресурс**: 8192 токена локальной модели нужно делить между "
        "system prompt, вопросом и чанками."
    )


def render() -> None:
    st.markdown(f"<style>{GHOST_CSS}</style>", unsafe_allow_html=True)
    st.title("Урок 28. Локальная LLM + RAG")
    st.caption(
        "Индекс Недели 5 → локальный retrieval → Qwen3.5-4B в LM Studio. "
        "Облачная модель используется только как baseline для сравнения."
    )
    health = _render_status()
    if not health:
        return
    result = st.session_state.get("l28_result")
    if result is None:
        saved = _request("GET", "/api/results")
        if saved.get("available"):
            result = saved.get("payload")
            st.session_state["l28_result"] = result
    running = bool(st.session_state.get("l28_job_id"))
    if running:
        _render_job()
        st.info("Идёт новый прогон; таблица обновится после завершения.")
        return
    recompute = st.checkbox(
        "Пересчитать локальные стратегии перед сравнением",
        value=False,
        help="Если выключено, «Сравнить с облаком» использует сохранённые локальные результаты.",
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button(
            "Прогнать локальные стратегии",
            type="primary",
            use_container_width=True,
            disabled=running,
        ):
            _start_job("local")
    with c2:
        if st.button("Сравнить с облаком", use_container_width=True, disabled=running):
            _start_job("compare", reuse_local=not recompute)
    with c3:
        if st.button("Только облако", use_container_width=True, disabled=running):
            _start_job("cloud")
    tabs = st.tabs(["Сравнение", "10 вопросов + ловушки", "Контекст", "Правила"])
    with tabs[0]:
        if result:
            st.caption(f"Результат от {result.get('generated_at', '—')}")
        _render_results(result or {})
    with tabs[1]:
        _render_questions(health)
    with tabs[2]:
        _render_context(result)
    with tabs[3]:
        _render_rules()
