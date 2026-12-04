"""Источники, цитаты и проверка цитат по исходным чанкам."""

from __future__ import annotations

import json
import re
from typing import Any

SOURCE_ID_RE = re.compile(r"^[sS]?(\d+)$")


def normalize_text(text: str) -> str:
    """Нормализовать регистр, ё/е, пунктуацию и пробелы для проверки цитаты."""
    value = (text or "").replace("\u00a0", " ")
    value = value.replace("ё", "е").replace("Ё", "Е")
    value = value.replace("«", '"').replace("»", '"').replace("“", '"').replace("”", '"')
    value = value.replace("’", "'").replace("—", "-").replace("–", "-")
    value = re.sub(r"[^\w\s/.-]", " ", value)
    return " ".join(value.lower().split())


def normalize_source_id(value: Any) -> str | None:
    raw = str(value or "").strip()
    match = SOURCE_ID_RE.match(raw)
    if not match:
        return None
    return f"S{int(match.group(1))}"


def parse_json_object(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Разобрать JSON, который модель может обернуть в markdown-блок."""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        raw = raw[start : end + 1]
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError) as exc:
        return None, f"JSON не разобран: {exc}"
    if not isinstance(parsed, dict):
        return None, "Модель вернула не JSON-объект."
    return parsed, None


def result_source_id(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {f"S{number}": result for number, result in enumerate(results, start=1)}


def public_source(source_id: str, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "source": result.get("source"),
        "section": result.get("section"),
        "chunk_id": result.get("chunk_id"),
    }


def build_context(results: list[dict[str, Any]]) -> str:
    blocks = []
    for number, result in enumerate(results, start=1):
        blocks.append(
            f"[S{number}] {result.get('source')} · {result.get('section') or result.get('title')} · "
            f"chunk_id={result.get('chunk_id')}\n{result.get('text') or ''}"
        )
    return "\n\n".join(blocks)


def quote_in_text(quote: str, text: str) -> bool:
    needle = normalize_text(quote)
    return bool(needle) and needle in normalize_text(text)


def validate_sources(
    payload: Any,
    by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(payload, list):
        return []
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in payload:
        if isinstance(item, str):
            source_id = normalize_source_id(item)
            if source_id and source_id not in seen and source_id in by_id:
                seen.add(source_id)
                result.append(public_source(source_id, by_id[source_id]))
            continue
        if not isinstance(item, dict):
            continue
        source_id = normalize_source_id(item.get("source_id") or item.get("id"))
        if not source_id or source_id in seen or source_id not in by_id:
            continue
        seen.add(source_id)
        result.append(public_source(source_id, by_id[source_id]))
    return result


def validate_quotes(
    payload: Any,
    by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(payload, list):
        return []
    result: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        source_id = normalize_source_id(item.get("source_id") or item.get("id"))
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        chunk = by_id.get(source_id or "")
        verified = bool(chunk and quote_in_text(text, str(chunk.get("text") or "")))
        result.append(
            {
                "source_id": source_id,
                "text": text,
                "verified": verified,
                "source": chunk.get("source") if chunk else None,
                "section": chunk.get("section") if chunk else None,
                "chunk_id": chunk.get("chunk_id") if chunk else None,
            }
        )
    return result
