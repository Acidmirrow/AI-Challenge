"""Страница урока 29: сравнение конфигураций локальной модели."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API_BASE = os.getenv("LESSON_29_API_BASE_URL", "http://localhost:8029").rstrip("/")
TIMEOUT = httpx.Timeout(60.0, connect=10.0)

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
        return {"_error": f"API урока 29 недоступен: {exc}"}
    try:
        payload = response.json()
    except ValueError:
        body = (response.text or "").strip()[:300]
        return {"_error": f"HTTP {response.status_code}: {body or 'пустой ответ API'}"}
    if response.status_code >= 400:
        detail = payload.get("detail") if isinstance(payload, dict) else None
        return {"_error": str(detail or f"HTTP {response.status_code}")}
    return payload if isinstance(payload, dict) else {"data": payload}


def _render_health() -> dict[str, Any]:
    health = _request("GET", "/api/health")
    if health.get("_error"):
        st.error(health["_error"])
        return {}
    local = health.get("local") or {}
    c1, c2, c3 = st.columns(3)
    c1.metric("Корпус", f"{health.get('chunks', {}).get('structure', 0)} чанков")
    c2.metric("LM Studio", "online" if local.get("reachable") else "offline")
    c3.metric("Вариантов", health.get("variant_count", 0))
    if local.get("models"):
        st.caption("Доступные модели: " + ", ".join(f"`{item}`" for item in local["models"]))
    return health


def _table(variants: list[dict[str, Any]]) -> None:
    st.dataframe(
        [
            {
                "Вариант": item.get("id"),
                "Модель": item.get("model"),
                "Квантование": item.get("quantization"),
                "Контекст": item.get("context"),
                "Шаблон": item.get("prompt_label"),
                "Верных": f"{item.get('correct', 0)}/{item.get('questions', 10)}",
                "RAM, ГБ": item.get("ram_gb"),
                "TTFT, с": item.get("avg_ttft_s"),
                "tok/s": item.get("avg_tokens_per_s"),
                "Формат": f"{item.get('format_valid', 0)}/10",
                "Загрузка, с": item.get("load_s"),
            }
            for item in variants
        ],
        use_container_width=True,
        hide_index=True,
    )


def _variant_by_id(variants: list[dict[str, Any]], variant_id: str) -> dict[str, Any] | None:
    return next((item for item in variants if item.get("id") == variant_id), None)


def _compact_row(item: dict[str, Any] | None) -> dict[str, Any]:
    if item is None:
        return {}
    return {
        "Вариант": item.get("id"),
        "Модель": item.get("model"),
        "Квантование": item.get("quantization"),
        "Контекст": item.get("context"),
        "Prompt": item.get("prompt_label"),
        "Верных": f"{item.get('correct', 0)}/{item.get('questions', 10)}",
        "Формат": f"{item.get('format_valid', 0)}/10",
        "RAM, ГБ": item.get("ram_gb"),
        "TTFT, с": item.get("avg_ttft_s"),
        "tok/s": item.get("avg_tokens_per_s"),
    }


def _render_comparison(payload: dict[str, Any]) -> None:
    variants = payload.get("variants") or []
    _table(variants)
    st.caption(
        "Верных — совпадение с эталонными терминами; формат — валидные JSON "
        "с источниками/цитатами; RAM — пик RSS процессов LM Studio; TTFT — время "
        "до первого токена; tok/s — скорость генерации."
    )
    selected = payload.get("selected")
    if selected:
        item = _variant_by_id(variants, selected)
        if item:
            st.markdown("### Выбранная конфигурация")
            st.markdown(
                f"**{item['id']}** · {item['model']} · {item['quantization']} · "
                f"контекст {item['context']} · {item['prompt_label']}"
            )
            st.caption(payload.get("selected_reason") or "")

    q4 = _variant_by_id(variants, "q4-4b-8k-strict")
    q8 = _variant_by_id(variants, "q8-4b-8k-strict")
    four = q4
    nine = _variant_by_id(variants, "q4-9b-8k-strict")
    short = _variant_by_id(variants, "q4-4b-8k-short")
    plain = _variant_by_id(variants, "q4-4b-8k-plain")
    contexts = [
        item
        for item in variants
        if item.get("id") in {"q4-4b-2k-strict", "q4-4b-4k-strict", "q4-4b-8k-strict"}
    ]
    contexts.sort(key=lambda item: int(item.get("context") or 0))

    st.markdown("### 1. Квантование: Q4 против Q8")
    if q4 and q8:
        st.dataframe([_compact_row(q4), _compact_row(q8)], use_container_width=True, hide_index=True)
        st.markdown(
            f"- **Качество:** {q4['correct']}/10 → {q8['correct']}/10 "
            f"({q8['correct'] - q4['correct']:+d}).\n"
            f"- **RAM:** {q4['ram_gb']} → {q8['ram_gb']} ГБ "
            f"({q8['ram_gb'] - q4['ram_gb']:+.2f}).\n"
            f"- **Скорость:** {q4['avg_tokens_per_s']} → {q8['avg_tokens_per_s']} tok/s "
            f"({q8['avg_tokens_per_s'] - q4['avg_tokens_per_s']:+.2f}).\n"
            f"- **Формат:** {q4['format_valid']}/10 → {q8['format_valid']}/10."
        )
        st.info(
            "Q8 не дал прироста качества: один ответ потерян, формат тоже стал хуже, "
            "а RAM выросла почти на 3 ГБ. Для этой задачи Q8 не оправдан."
        )

    st.markdown("### 2. Размер: 4B против 9B")
    if four and nine:
        st.dataframe([_compact_row(four), _compact_row(nine)], use_container_width=True, hide_index=True)
        st.markdown(
            f"- **Качество:** {four['correct']}/10 → {nine['correct']}/10 "
            f"({nine['correct'] - four['correct']:+d}).\n"
            f"- **TTFT:** {four['avg_ttft_s']} → {nine['avg_ttft_s']} с "
            f"({nine['avg_ttft_s'] - four['avg_ttft_s']:+.3f}).\n"
            f"- **Скорость:** {four['avg_tokens_per_s']} → {nine['avg_tokens_per_s']} tok/s.\n"
            f"- **Формат:** {four['format_valid']}/10 → {nine['format_valid']}/10.\n"
            f"- **Веса:** 3.06 ГБ у 4B против 5.98 ГБ у 9B; 9B требует заметно больше памяти."
        )
        st.info(
            "Большая модель не выиграла: качество ниже на один ответ, TTFT почти "
            "вдвое больше, формат хуже. При нехватке памяти 4B Q4 выгоднее."
        )

    st.markdown("### 3. Контекстное окно")
    if contexts:
        st.dataframe([_compact_row(item) for item in contexts], use_container_width=True, hide_index=True)
        best_context = max(contexts, key=lambda item: int(item.get("correct") or 0))
        st.markdown(
            f"- На этом прогоне лучший результат у **{best_context['context']} токенов**: "
            f"{best_context['correct']}/10.\n"
            "- 2K даёт максимум ответов, но оставляет мало запаса под system prompt и "
            "будущие длинные чанки.\n"
            "- 4K/8K проигрывают на одном-двух вопросах, зато устойчивее для реальных "
            "запросов; выбран 8K."
        )

    st.markdown("### 4. Prompt-шаблоны")
    prompt_items = [item for item in (q4, short, plain) if item]
    if prompt_items:
        st.dataframe([_compact_row(item) for item in prompt_items], use_container_width=True, hide_index=True)
        if q4 and short:
            st.markdown(
                f"- **Short vs strict:** качество {short['correct']}/10 против "
                f"{q4['correct']}/10, формат {short['format_valid']}/10 против "
                f"{q4['format_valid']}/10 — прироста нет."
            )
        if plain:
            st.markdown(
                f"- **Plain:** {plain['correct']}/10 по терминам, но "
                f"{plain['format_valid']}/10 валидного формата: нет источников и цитат. "
                "Для RAG это неприемлемо."
            )
        st.info(
            "Строгий JSON — единственный шаблон, который одновременно держит "
            "качество и формат. Plain улучшает свободный ответ, но ломает контракт RAG."
        )

    st.markdown("### Итоговый вывод")
    st.success(
        "Выбрана Qwen3.5-4B Q4 MLX 4bit, контекст 8192, строгий JSON с цитатами: "
        "8/10 верных, 9/10 валидного формата, 40.34 tok/s, TTFT 4.735 с, 4.86 ГБ RSS. "
        "Это лучший баланс качества, памяти и скорости для данного RAG-кейса."
    )
    st.caption(
        "Ограничения: один прогон на 10 вопросах, температура 0.1; RSS на macOS "
        "не включает всю unified/GPU-память, поэтому 9B по RAM сравнивается также "
        "по размеру весов."
    )


def _render_method() -> None:
    st.markdown(
        "### Что сравниваем\n"
        "- **Q4 vs Q8**: одна модель Qwen3.5-4B в MLX 4bit и GGUF Q8_0.\n"
        "- **Размер**: Qwen3.5-4B против Qwen3.5-9B, оба в 4bit.\n"
        "- **Контекст**: 2048, 4096 и 8192 токена на Q4 4B.\n"
        "- **Prompt-шаблоны**: строгий JSON с цитатами, короткий JSON и обычный текст.\n\n"
        "### Метрики\n"
        "10 контрольных вопросов, одинаковый RAG-контекст top-5; correct — совпадение "
        "с эталонными терминами; RAM — max RSS процессов LM Studio; TTFT и tok/s — "
        "из stats native API. Замеры делает `scripts/benchmark.py` на хосте, потому что "
        "он переключает модели через `lms load`."
    )
    st.code(
        'python3 "Lesson 29/app/scripts/benchmark.py"',
        language="bash",
    )


def _render_rules() -> None:
    st.markdown(
        "### Как выбирать\n"
        "1. Сначала проверяйте **RAM и TTFT**: локальная модель должна помещаться "
        "в память вместе с KV-кэшем и системой.\n"
        "2. Q8 имеет смысл, только если качество заметно выше при приемлемой RAM и "
        "скорости; иначе Q4 выгоднее.\n"
        "3. При нехватке памяти сравнивайте не только «сжать большую», но и "
        "«взять меньшую»: меньшая модель может дать лучший TTFT и сравнимый recall.\n"
        "4. Prompt-шаблон — самый дешёвый рычаг: строгая схема повышает формат, "
        "короткий ответ снижает TTFT/tok, но может потерять факты.\n"
        "5. Фиксируйте выбранную конфигурацию в конфиге и повторяйте замер после "
        "смены модели, контекста или шаблона."
    )


def render() -> None:
    st.markdown(f"<style>{GHOST_CSS}</style>", unsafe_allow_html=True)
    st.title("Урок 29. Оптимизация локальной LLM")
    st.caption(
        "Q4/Q8 → размер модели → контекст → prompt-шаблон: выбираем конфигурацию "
        "по качеству, RAM, TTFT и скорости."
    )
    health = _render_health()
    if not health:
        return
    data = _request("GET", "/api/benchmark")
    if data.get("_error"):
        st.info(data["_error"])
        _render_method()
        return
    st.caption(f"Замеры от {data.get('generated_at', '—')}")
    tabs = st.tabs(["Сравнение", "Методика", "Правила выбора"])
    with tabs[0]:
        _render_comparison(data)
    with tabs[1]:
        _render_method()
    with tabs[2]:
        _render_rules()
