"""Веб-приложение урока 27: локальная LLM со streaming и отменой."""

from __future__ import annotations

import json
import os
import uuid
from typing import Any, Iterator

import httpx
import streamlit as st

API = os.getenv("LESSON_27_API_BASE_URL", "http://localhost:8027").rstrip("/")
TIMEOUT = httpx.Timeout(600.0, connect=10.0)


def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.request(method, f"{API}{path}", **kwargs)
    except httpx.HTTPError as exc:
        return {"_error": f"API урока 27 недоступен: {exc}"}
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


def _session_id() -> str:
    if "l27_session" not in st.session_state:
        st.session_state["l27_session"] = uuid.uuid4().hex[:12]
    return str(st.session_state["l27_session"])


def _stream(prompt: str, *, simulate_failure_after: int = 0) -> Iterator[tuple[str, dict[str, Any]]]:
    """Читать SSE локального API и отдавать события по одному."""
    body = {
        "session_id": _session_id(),
        "prompt": prompt,
        "max_tokens": 512,
        "temperature": 0.2,
        "simulate_failure_after": simulate_failure_after,
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(600.0, connect=10.0)) as client:
            with client.stream("POST", f"{API}/api/chat/stream", json=body) as response:
                if response.status_code >= 400:
                    try:
                        payload = response.json()
                    except ValueError:
                        payload = {"detail": response.text}
                    yield "error", {"message": payload.get("detail") or str(payload)}
                    return
                event = ""
                for raw in response.iter_lines():
                    if not raw:
                        continue
                    if raw.startswith("event:"):
                        event = raw[6:].strip()
                        continue
                    if not raw.startswith("data:"):
                        continue
                    try:
                        data = json.loads(raw[5:].strip())
                    except ValueError:
                        continue
                    yield event or "event", data
    except httpx.HTTPError as exc:
        yield "error", {"message": f"Соединение с потоком оборвалось: {exc}"}


def _render_status(status: dict[str, Any]) -> None:
    local = status.get("local") or {}
    active = (status.get("generation") or {}).get("active") or []
    first, second, third, fourth = st.columns(4)
    first.metric("LM Studio", "онлайн" if local.get("reachable") else "офлайн")
    second.metric("Модель", local.get("selected_model") or "—")
    third.metric("Контекст", f"{local.get('context_length', '—')} ток.")
    fourth.metric("Активных", len(active))
    st.caption(
        f"Endpoint: `{local.get('base_url', '—')}` · "
        f"режим: **локальный**, без облачных моделей"
    )
    if not local.get("reachable"):
        st.error(
            "Модель не запущена. На macOS:\n\n"
            "```bash\n~/.lmstudio/bin/lms server start\n"
            "~/.lmstudio/bin/lms load qwen/qwen3.5-4b --context-length 8192 -y\n```"
        )
        if local.get("error"):
            st.code(str(local["error"]))
    if active:
        st.info(f"Идёт генерация: `{active[0].get('request_id')}`")


def _render_lifecycle_controls(status: dict[str, Any]) -> None:
    local = status.get("local") or {}
    left, right = st.columns(2)
    with left:
        if st.button("Загрузить модель в память", key="l27_load"):
            with st.spinner("Читаем веса и инициализируем backend…"):
                result = _request("POST", "/api/model/load", json={"context_length": 8192})
            if result.get("_error"):
                st.error(result["_error"])
            else:
                st.success(f"Модель загружена за {result.get('elapsed_s')} с")
                st.rerun()
    with right:
        if st.button("Выгрузить модель", key="l27_unload"):
            result = _request("POST", "/api/model/unload")
            if result.get("_error"):
                st.error(result["_error"])
            else:
                st.success("Модель выгружена — следующий запрос покажет загрузку.")
                st.rerun()
    if local.get("selected_model"):
        st.caption(f"Текущая модель: `{local['selected_model']}`")


def _append(message: dict[str, Any]) -> None:
    st.session_state.setdefault("l27_messages", []).append(message)


def _render_messages() -> None:
    for item in st.session_state.get("l27_messages", []):
        role = item.get("role")
        if role == "user":
            st.chat_message("user").markdown(item.get("content") or "")
        else:
            with st.chat_message("assistant"):
                st.markdown(item.get("content") or "_(пусто)_")
                if item.get("error"):
                    st.error(item["error"])
                if item.get("notice"):
                    st.warning(item["notice"])
                if item.get("stats"):
                    stats = item["stats"]
                    st.caption(
                        f"{stats.get('total_output_tokens', 0)} токенов · "
                        f"{round(float(stats.get('tokens_per_second') or 0), 1)} ток/с · "
                        f"TTFT {stats.get('time_to_first_token_seconds', '—')} с"
                    )


def _start_job(prompt: str, *, simulate_failure_after: int = 0) -> bool:
    if st.session_state.get("l27_active_session"):
        st.warning("Дождитесь завершения текущей генерации.")
        return False
    result = _request(
        "POST",
        "/api/chat/jobs",
        json={
            "session_id": _session_id(),
            "prompt": prompt,
            "max_tokens": 512,
            "temperature": 0.2,
            "simulate_failure_after": simulate_failure_after,
        },
    )
    if result.get("_error"):
        st.error(result["_error"])
        return False
    _append({"role": "user", "content": prompt})
    st.session_state["l27_active_session"] = _session_id()
    st.session_state["l27_active_simulate"] = simulate_failure_after
    return True


def _finalize_job(job: dict[str, Any]) -> None:
    status = str(job.get("status") or "")
    _append(
        {
            "role": "assistant",
            "content": job.get("text") or "",
            "error": job.get("error"),
            "notice": "Генерация остановлена" if status == "cancelled" else None,
            "stats": job.get("stats") or {},
        }
    )
    st.session_state.pop("l27_active_session", None)


@st.fragment(run_every="500ms")
def _render_active_job() -> None:
    session_id = st.session_state.get("l27_active_session")
    if not session_id:
        return
    result = _request("GET", f"/api/chat/jobs/{session_id}")
    if result.get("_error"):
        st.session_state.pop("l27_active_session", None)
        st.error(result["_error"])
        return
    job = result.get("job") or {}
    status = str(job.get("status") or "running")
    stage = str(job.get("stage") or "Генерация")
    progress = float(job.get("progress") or 0)
    text = str(job.get("text") or "")
    st.markdown("### Ответ")
    if text:
        st.markdown(text)
    else:
        st.caption("Пока нет токенов — модель готовит первый фрагмент.")
    st.caption(f"{stage} · {progress:.0%} · фрагментов: {job.get('chunks', 0)}")
    if status == "running":
        st.progress(min(max(progress, 0.0), 1.0))
        if st.button("Остановить генерацию", key="l27_stop_active"):
            cancel = _request(
                "POST",
                f"/api/chat/jobs/{session_id}/cancel",
            )
            if cancel.get("_error"):
                st.warning(cancel["_error"])
            else:
                st.warning("Остановка отправлена.")
            st.rerun()
        return
    _finalize_job(job)
    st.rerun()



def _render_chat(status: dict[str, Any]) -> None:
    _render_lifecycle_controls(status)
    _render_messages()
    active = st.session_state.get("l27_active_session")
    if active:
        st.info(f"Идёт генерация `{active}` — кнопка остановки активна.")
        _render_active_job()
        return
    prompt = st.chat_input("Сообщение… (Enter — отправить)")
    if prompt:
        if _start_job(prompt.strip()):
            st.rerun()
    left, right = st.columns(2)
    with left:
        if st.button("Проверить обрыв ответа", key="l27_fail"):
            if _start_job("Как работает локальная модель?", simulate_failure_after=3):
                st.rerun()
    with right:
        if st.button("Обновить состояние", key="l27_refresh"):
            st.rerun()
    if not st.session_state.get("l27_messages"):
        st.info(
            "Запустите модель, затем отправьте вопрос. Ответ приходит частями: "
            "видно загрузку, обработку промпта и каждый delta."
        )


def _render_lifecycle(status: dict[str, Any]) -> None:
    st.markdown(
        "### Жизненный цикл одного запроса\n\n"
        "1. `POST /api/chat/stream` создаёт request и блокирует второй запрос "
        "для этой сессии.\n"
        "2. LM Studio присылает `model_load.start/progress/end`, если модель "
        "ещё не в памяти.\n"
        "3. `prompt_processing.*` показывает обработку входа.\n"
        "4. `message.delta` обновляет текст в интерфейсе до конца ответа.\n"
        "5. `chat.end` приносит статистику, `done` закрывает поток.\n\n"
        "**Второй запрос:** API отвечает `409 generation_in_progress`, "
        "пока первый stream не завершён.\n\n"
        "**Пользователь ушёл:** API проверяет отключение клиента и закрывает "
        "upstream-соединение; отдельная кнопка вызывает `/api/chat/cancel`."
    )
    _render_lifecycle_controls(status)


def _render_failures(status: dict[str, Any]) -> None:
    st.markdown(
        "### Проверка отказов\n\n"
        "- **Модель не запущена** — статус `офлайн`, команда запуска и текст "
        "ошибки от API.\n"
        "- **Не хватает памяти / файла** — `POST /api/model/load` возвращает "
        "ошибку; интерфейс не оставляет пустой экран.\n"
        "- **Обрыв посреди ответа** — тест ниже получает первый delta, затем "
        "API возвращает событие `error`; уже полученный текст сохраняется и "
        "помечается ошибкой."
    )
    if st.button("Проверить обрыв генерации", key="l27_fail_page"):
        if _start_job("Расскажи, зачем нужен health-check.", simulate_failure_after=3):
            st.rerun()
    st.caption(
        "Тестовый обрыв включается только флагом `simulate_failure_after` в API; "
        "в обычном чате он равен 0."
    )


def render() -> None:
    st.markdown("## Урок 27. Интеграция локальной LLM в приложение")
    st.caption(
        "Веб-приложение отправляет запросы только в LM Studio, показывает "
        "загрузку модели, стримит ответ по частям и умеет останавливаться."
    )
    status = _request("GET", "/api/health")
    if status.get("_error"):
        st.error(status["_error"])
        return
    _render_status(status)
    views = ["Чат", "Жизненный цикл", "Отказы", "Правила"]
    view = st.radio(
        "Раздел",
        views,
        horizontal=True,
        key="l27_view",
        label_visibility="collapsed",
    )
    st.markdown(
        """
        <style>
        .st-key-l27_view [role="radiogroup"] {
            gap: .45rem;
            border-bottom: 1px solid rgba(128,128,128,.22);
            padding-bottom: .25rem;
            margin-bottom: .7rem;
        }
        .st-key-l27_view label { padding: .22rem .15rem !important; opacity: .58; }
        .st-key-l27_view label:has(input:checked) {
            opacity: 1; font-weight: 650; border-bottom: 2px solid #ffb268;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    if view == views[0]:
        _render_chat(status)
    elif view == views[1]:
        _render_lifecycle(status)
    elif view == views[2]:
        _render_failures(status)
    else:
        st.markdown(
            "**Почему локально:** приложение не отправляет данные в облако; "
            "все токены генерирует модель на этом Mac.\n\n"
            "**Почему стрим:** ожидание целиком выглядит как зависание; "
            "delta-события показывают прогресс и позволяют остановить работу.\n\n"
            "**Почему один stream на сессию:** два параллельных запроса делят "
            "GPU/память и портят UX; второй получает явный 409.\n\n"
            "**Почему cancel:** закрытие вкладки или кнопка «Остановить» "
            "освобождают модель для следующего запроса."
        )
