"""Замеры урока 29: Q4/Q8, размер модели, контекст и prompt-шаблоны.

Запускать на macOS из корня проекта:
    python3 "Lesson 29/app/scripts/benchmark.py"

Скрипт меняет загруженную модель в LM Studio, поэтому запускается на хосте,
а не внутри контейнера.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

APP = Path(__file__).resolve().parents[1]
os.environ.setdefault("LESSON29_CORPUS_DIR", str(APP / "api" / "corpus"))
sys.path.insert(0, str(APP / "api"))

from app.citations import (  # noqa: E402
    build_context,
    parse_json_object,
    result_source_id,
    validate_quotes,
    validate_sources,
)
from app.questions import CONTROL_QUESTIONS  # noqa: E402
from app.rag import SYSTEM_CITATIONS  # noqa: E402
from app.retrieval import (  # noqa: E402
    DEFAULT_CANDIDATE_K,
    DEFAULT_THRESHOLD,
    DEFAULT_TOP_K,
    VARIANT_BY_ID,
    answer_score,
    get_bundle,
)

LMS = Path.home() / ".lmstudio" / "bin" / "lms"
NATIVE = "http://127.0.0.1:1234/api/v1"
OUT = APP / "data" / "benchmark29.json"
MAX_TOKENS = 700


@dataclass(frozen=True)
class Variant:
    id: str
    model: str
    quantization: str
    context: int
    prompt: str
    note: str


VARIANTS: tuple[Variant, ...] = (
    Variant("q4-4b-8k-strict", "qwen/qwen3.5-4b", "Q4 (MLX 4bit)", 8192, "strict", "Базовый вариант"),
    Variant("q8-4b-8k-strict", "qwen3.5-4b", "Q8_0 (GGUF)", 8192, "strict", "То же семейство, 8-bit"),
    Variant("q4-4b-4k-strict", "qwen/qwen3.5-4b", "Q4 (MLX 4bit)", 4096, "strict", "Контекст 4096"),
    Variant("q4-4b-2k-strict", "qwen/qwen3.5-4b", "Q4 (MLX 4bit)", 2048, "strict", "Контекст 2048"),
    Variant("q4-4b-8k-short", "qwen/qwen3.5-4b", "Q4 (MLX 4bit)", 8192, "short", "Короткий JSON, короткие цитаты"),
    Variant("q4-4b-8k-plain", "qwen/qwen3.5-4b", "Q4 (MLX 4bit)", 8192, "plain", "Без JSON: обычный текст"),
    Variant("q4-9b-8k-strict", "qwen/qwen3.5-9b", "Q4 (MLX 4bit)", 8192, "strict", "9B вместо 4B"),
)

PROMPT_LABELS = {
    "strict": "Строгий JSON + цитаты",
    "short": "Короткий JSON + короткие цитаты",
    "plain": "Обычный текст без JSON",
}


def run(args: list[str], timeout: int = 900) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)


def lms(*args: str, timeout: int = 900) -> subprocess.CompletedProcess[str]:
    return run([str(LMS), *args], timeout=timeout)


def clean(text: str) -> str:
    return re.sub(r"\r", "\n", text or "").strip()


def unload_all() -> None:
    lms("unload", "--all", timeout=60)


def load(model: str, context: int) -> dict[str, Any]:
    unload_all()
    started = time.perf_counter()
    result = lms("load", model, "--context-length", str(context), "-y")
    elapsed = round(time.perf_counter() - started, 2)
    return {
        "ok": result.returncode == 0,
        "load_s": elapsed,
        "output": clean(result.stdout or result.stderr)[-800:],
    }


def ram_gb() -> float:
    result = run(["ps", "-axo", "rss=,command="], timeout=20)
    rss_kb = 0
    for line in (result.stdout or "").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        command = parts[1]
        if "LM Studio" in command or "mlx" in command.lower() or "llama.cpp" in command:
            try:
                rss_kb += int(parts[0])
            except ValueError:
                pass
    return round(rss_kb / 1024 / 1024, 2)


def native_chat(model: str, system: str, user: str, max_tokens: int = MAX_TOKENS) -> tuple[dict[str, Any] | None, str | None, float]:
    body = {
        "model": model,
        "input": user,
        "system_prompt": system,
        "max_output_tokens": max_tokens,
        "temperature": 0.1,
        "reasoning": "off",
        "stream": False,
    }
    request = urllib.request.Request(
        f"{NATIVE}/chat",
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer lm-studio"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            payload = json.loads(response.read().decode())
        return payload, None, time.perf_counter() - started
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}: {exc.read().decode()[:300]}", time.perf_counter() - started
    except Exception as exc:  # noqa: BLE001
        return None, str(exc), time.perf_counter() - started


def prompt_for(template: str, question: str, context: str) -> tuple[str, str]:
    if template == "strict":
        system = SYSTEM_CITATIONS
    elif template == "short":
        system = (
            SYSTEM_CITATIONS
            + "\n6. Ответь не длиннее двух предложений; цитата — не длиннее 120 символов."
        )
    else:
        system = (
            "Ты помощник по технической документации. Ответь на вопрос по-русски "
            "кратко и по существу, опираясь только на фрагменты. Не используй JSON. "
            "В конце укажи раздел источника."
        )
    user = f"Вопрос: {question}\n\nФрагменты:\n{context}\n\nОтвет:"
    return system, user


def parse_answer(template: str, text: str, by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if template == "plain":
        return {
            "answer": text.strip(),
            "sources": [],
            "quotes": [],
            "format_valid": False,
            "format_error": "plain-шаблон не требует JSON",
        }
    parsed, error = parse_json_object(text)
    answer = str((parsed or {}).get("answer") or "").strip() or text.strip()
    sources = validate_sources((parsed or {}).get("sources"), by_id)
    quotes = validate_quotes((parsed or {}).get("quotes"), by_id)
    if parsed is None:
        return {
            "answer": answer,
            "sources": [],
            "quotes": [],
            "format_valid": False,
            "format_error": error or "не JSON",
        }
    verified = [quote for quote in quotes if quote.get("verified")]
    valid = bool(answer) and bool(sources) and bool(verified)
    return {
        "answer": answer,
        "sources": sources,
        "quotes": quotes,
        "format_valid": valid,
        "format_error": None if valid else "нет источников или проверенных цитат",
    }


def measure_variant(variant: Variant, cases: list[dict[str, Any]]) -> dict[str, Any]:
    print(f"\n=== {variant.id} · {variant.model} ctx={variant.context}", flush=True)
    loaded = load(variant.model, variant.context)
    if not loaded["ok"]:
        return {
            "id": variant.id,
            "model": variant.model,
            "quantization": variant.quantization,
            "context": variant.context,
            "prompt": variant.prompt,
            "prompt_label": PROMPT_LABELS[variant.prompt],
            "note": variant.note,
            "error": loaded["output"] or "модель не загрузилась",
            "correct": 0,
            "questions": len(cases),
            "format_valid": 0,
            "load_s": loaded["load_s"],
            "ram_gb": 0.0,
            "avg_ttft_s": 0.0,
            "avg_tokens_per_s": 0.0,
        }
    ram_before = ram_gb()
    rows: list[dict[str, Any]] = []
    started = time.perf_counter()
    for index, case in enumerate(cases, start=1):
        question = case["question"]
        system, user = prompt_for(variant.prompt, question.question, case["context"])
        payload, error, elapsed = native_chat(variant.model, system, user)
        ram_now = ram_gb()
        if error or payload is None:
            rows.append(
                {
                    "id": question.id,
                    "question": question.question,
                    "answer": "",
                    "error": error,
                    "correct": False,
                    "format_valid": False,
                    "ttft_s": 0.0,
                    "tokens_per_second": 0.0,
                    "elapsed_s": round(elapsed, 3),
                    "ram_gb": ram_now,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                }
            )
            print(f"  {index}/10 error: {error}", flush=True)
            continue
        stats = payload.get("stats") or {}
        content = "".join(
            str(item.get("content") or "")
            for item in payload.get("output") or []
            if item.get("type") == "message"
        )
        by_id = result_source_id(case["results"])
        parsed = parse_answer(variant.prompt, content, by_id)
        score = answer_score(question, parsed["answer"], context=case["context"])
        ttft = float(stats.get("time_to_first_token_seconds") or 0)
        tps = float(stats.get("tokens_per_second") or 0)
        rows.append(
            {
                "id": question.id,
                "question": question.question,
                "answer": parsed["answer"],
                "sources": parsed["sources"],
                "quotes": parsed["quotes"],
                "format_valid": parsed["format_valid"],
                "format_error": parsed["format_error"],
                "correct": bool(score.get("correct")),
                "matched_terms": score.get("matched_terms") or [],
                "ttft_s": round(ttft, 3),
                "tokens_per_second": round(tps, 2),
                "elapsed_s": round(elapsed, 3),
                "ram_gb": ram_now,
                "prompt_tokens": int(stats.get("input_tokens") or 0),
                "completion_tokens": int(stats.get("total_output_tokens") or 0),
            }
        )
        print(
            f"  {index}/10 correct={rows[-1]['correct']} fmt={rows[-1]['format_valid']} "
            f"ttft={ttft:.2f}s tok/s={tps:.1f}",
            flush=True,
        )
    valid_rows = [row for row in rows if not row.get("error")]
    avg_ttft = sum(row["ttft_s"] for row in valid_rows) / len(valid_rows) if valid_rows else 0
    avg_tps = (
        sum(row["tokens_per_second"] for row in valid_rows) / len(valid_rows)
        if valid_rows
        else 0
    )
    return {
        "id": variant.id,
        "model": variant.model,
        "quantization": variant.quantization,
        "context": variant.context,
        "prompt": variant.prompt,
        "prompt_label": PROMPT_LABELS[variant.prompt],
        "note": variant.note,
        "error": None,
        "correct": sum(1 for row in rows if row.get("correct")),
        "questions": len(rows),
        "format_valid": sum(1 for row in rows if row.get("format_valid")),
        "load_s": loaded["load_s"],
        "ram_gb": round(max([ram_before, *[row["ram_gb"] for row in rows]]), 2),
        "avg_ttft_s": round(avg_ttft, 3),
        "avg_tokens_per_s": round(avg_tps, 2),
        "total_elapsed_s": round(time.perf_counter() - started, 2),
        "rows": rows,
    }


def main() -> int:
    if not LMS.is_file():
        print(f"LM Studio CLI не найден: {LMS}", file=sys.stderr)
        return 1
    lms("server", "start", timeout=30)
    bundle = get_bundle()
    cases = []
    for question in CONTROL_QUESTIONS:
        found = bundle.structure.search_variant(
            question.question,
            VARIANT_BY_ID["hybrid"],
            candidate_k=DEFAULT_CANDIDATE_K,
            top_k=DEFAULT_TOP_K,
            threshold=DEFAULT_THRESHOLD,
        )
        cases.append(
            {
                "question": question,
                "results": found["results"],
                "context": build_context(found["results"]),
            }
        )
    print(f"questions={len(cases)} variants={len(VARIANTS)}", flush=True)
    variants = [measure_variant(variant, cases) for variant in VARIANTS]
    successful = [item for item in variants if not item.get("error")]
    # Для RAG важны и ответы, и валидные источники/цитаты. Отбрасываем plain,
    # у которого format=0, и слишком маленький контекст без запаса.
    qualified = [
        item
        for item in successful
        if int(item.get("format_valid") or 0) >= 8
        and int(item.get("context") or 0) >= 4096
    ]
    best = max(qualified, key=lambda item: (item["correct"], -item["ram_gb"]), default=None)
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "questions": [question.public() for question in CONTROL_QUESTIONS],
        "variants": variants,
        "selected": best["id"] if best else None,
        "selected_reason": (
            f"Максимум верных среди конфигураций с валидным форматом и запасом "
            f"контекста: {best['correct']}/10; RAM {best['ram_gb']} ГБ; "
            f"TTFT {best['avg_ttft_s']} с; {best['avg_tokens_per_s']} tok/s."
            if best
            else "Ни один вариант не прошёл фильтр качества."
        ),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
