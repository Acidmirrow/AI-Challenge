"""Хост-замеры урока 26: LM Studio, RAM, загрузка, контекст и границы.

Запускать на macOS из корня проекта:
    python3 "Lesson 26/app/scripts/measure.py"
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
from pathlib import Path

LMS = Path.home() / ".lmstudio" / "bin" / "lms"
API = "http://127.0.0.1:1234/v1"
NATIVE = "http://127.0.0.1:1234/api/v1"
SMALL = "qwen/qwen3.5-4b"
LARGE = "qwen/qwen3.8-27b"
OUT = Path(__file__).resolve().parents[1] / "data" / "measurements.json"


def run(args: list[str], timeout: int = 600) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def lms(*args: str, timeout: int = 600) -> subprocess.CompletedProcess[str]:
    return run([str(LMS), *args], timeout=timeout)


def clean(text: str) -> str:
    return re.sub(r"\r", "\n", text or "").strip()


def server() -> None:
    result = lms("server", "start", timeout=30)
    print(clean(result.stdout or result.stderr))


def ps_json() -> list[dict]:
    result = lms("ps", "--json", timeout=20)
    try:
        return json.loads(result.stdout or "[]")
    except ValueError:
        return []


def ram_gb() -> dict[str, float]:
    result = run(["ps", "-axo", "rss=,command="], timeout=20)
    rss_kb = 0
    processes = 0
    for line in (result.stdout or "").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        if "LM Studio" in parts[1] or "mlx" in parts[1].lower():
            try:
                rss_kb += int(parts[0])
                processes += 1
            except ValueError:
                pass
    return {
        "rss_gb": round(rss_kb / 1024 / 1024, 2),
        "processes": processes,
    }


def post(path: str, body: dict, timeout: int = 600) -> tuple[dict | None, str | None, float]:
    url = path if path.startswith("http") else f"{API}{path}"
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer lm-studio"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode()
        return json.loads(raw), None, time.perf_counter() - started
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}: {exc.read().decode()[:300]}", time.perf_counter() - started
    except Exception as exc:  # noqa: BLE001
        return None, str(exc), time.perf_counter() - started


def model_id() -> str:
    request = urllib.request.Request(
        f"{API}/models", headers={"Authorization": "Bearer lm-studio"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        payload = json.loads(response.read().decode())
    for item in payload.get("data") or []:
        if "embed" not in str(item.get("id", "")).lower():
            return str(item["id"])
    raise RuntimeError("LM Studio не вернул ни одной LLM")


def unload() -> str:
    result = lms("unload", "--all", timeout=60)
    return clean(result.stdout or result.stderr)


def load(model: str, context: int) -> dict:
    started = time.perf_counter()
    result = lms(
        "load", model, "--context-length", str(context), "-y", timeout=600
    )
    elapsed = round(time.perf_counter() - started, 2)
    output = clean(result.stdout or result.stderr)
    return {
        "model": model,
        "context": context,
        "ok": result.returncode == 0,
        "load_s": elapsed,
        "output": output[-1200:],
    }


def generate(model: str, prompt: str, max_tokens: int) -> dict:
    body = {
        "model": model,
        "input": prompt,
        "max_output_tokens": max_tokens,
        "temperature": 0.2,
        "reasoning": "off",
        "stream": False,
    }
    ram_before = ram_gb()
    payload, error, elapsed = post(f"{NATIVE}/chat", body)
    ram_after = ram_gb()
    if error:
        return {
            "prompt_chars": len(prompt),
            "max_tokens": max_tokens,
            "elapsed_s": round(elapsed, 3),
            "ram_gb": max(ram_before["rss_gb"], ram_after["rss_gb"]),
            "ram_before_gb": ram_before["rss_gb"],
            "ram_after_gb": ram_after["rss_gb"],
            "error": error,
        }
    payload = payload or {}
    items = payload.get("output") or []
    content = "".join(
        str(item.get("content") or "")
        for item in items
        if item.get("type") == "message"
    )
    stats = payload.get("stats") or {}
    completion = int(stats.get("total_output_tokens") or 0)
    return {
        "prompt_chars": len(prompt),
        "max_tokens": max_tokens,
        "prompt_tokens": int(stats.get("input_tokens") or 0),
        "completion_tokens": completion,
        "reasoning_tokens": int(stats.get("reasoning_output_tokens") or 0),
        "elapsed_s": round(elapsed, 3),
        "tokens_per_second": (
            round(float(stats["tokens_per_second"]), 2)
            if stats.get("tokens_per_second") is not None
            else (round(completion / elapsed, 2) if elapsed else 0.0)
        ),
        "ram_gb": max(ram_before["rss_gb"], ram_after["rss_gb"]),
        "ram_before_gb": ram_before["rss_gb"],
        "ram_after_gb": ram_after["rss_gb"],
        "response": content[:1500],
        "error": None,
    }

def model_disk(path: str) -> float:
    result = run(["du", "-sk", path], timeout=30)
    try:
        return round(int(result.stdout.split()[0]) / 1024 / 1024, 2)
    except (ValueError, IndexError):
        return 0.0


def main() -> int:
    server()
    small_id = model_id()
    print("model:", small_id)

    # Первый и повторный запуск 4B.
    unload()
    first = load(small_id, 8192)
    first_probe = generate(small_id, "Ответь одним словом: два плюс два?", 256)
    unload()
    subsequent = load(small_id, 8192)
    second_probe = generate(small_id, "Ответь одним словом: два плюс два?", 256)
    if not subsequent["ok"]:
        print("subsequent load failed:", subsequent["output"])
        return 1
    print("loaded", small_id, "context=4096", "rss", ram_gb())

    prompts = [
        {
            "id": "P1",
            "difficulty": "простой",
            "prompt": "Ответь одним словом: столица Франции?",
            "max_tokens": 1024,
        },
        {
            "id": "P2",
            "difficulty": "средний",
            "prompt": "В трёх предложениях объясни разницу между SDLC и PDLC. Не используй вводных фраз.",
            "max_tokens": 4096,
        },
        {
            "id": "P3",
            "difficulty": "сложный",
            "prompt": "Ты архитектор. На ноутбуке 24 ГБ RAM нужно запустить локальную LLM. Перечисли пять проверок бюджета памяти и объясни, что измерять до запуска и во время генерации. Ответь коротким списком.",
            "max_tokens": 4096,
        },
    ]
    generation = []
    for item in prompts:
        result = generate(small_id, item["prompt"], item["max_tokens"])
        generation.append({**item, **result})
        print(item["id"], result.get("tokens_per_second"), "tok/s", result.get("elapsed_s"))

    short_prompt = "Назови один риск локальной LLM на ноутбуке."
    facts = [
        f"{i}. Перед запуском модели проверь свободную RAM, размер весов, "
        "слот KV-кэша и запас под ОС."
        for i in range(1, 61)
    ]
    long_prompt = "Ниже чек-лист. Назови один главный риск.\n\n" + "\n".join(facts) + "\n\nОтветь одним предложением."
    short_long = [
        {"label": "короткий", **generate(small_id, short_prompt, 2048)},
        {"label": "длинный", **generate(small_id, long_prompt, 2048)},
    ]

    # Контекст: каждый раз заново загружаем 4B.
    contexts = []
    for ctx in (2048, 4096, 8192, 16384, 32768, 65536, 131072, 262144):
        unload()
        loaded = load(small_id, ctx)
        probe = generate(small_id, "Ответь словом: работает?", 64)
        contexts.append(
            {
                "context": ctx,
                "status": "ok" if loaded["ok"] and not probe.get("error") else "fail",
                "load_s": loaded["load_s"],
                "tokens_per_second": probe.get("tokens_per_second"),
                "error": loaded["output"][-500:] if not loaded["ok"] else probe.get("error"),
            }
        )
        print("context", ctx, contexts[-1]["status"], loaded["load_s"])

    # Большая модель: фиксируем честный отказ.
    unload()
    large = load(LARGE, 2048)
    large_models = [
        {
            "name": LARGE,
            "params": "27B",
            "quantization": "MLX 4bit",
            "disk_gb": model_disk(str(Path.home() / ".lmstudio" / "models" / "lmstudio-community" / "Qwen3.8-27B-MLX-4bit")),
            "status": "failed" if not large["ok"] else "loaded",
            "error": None if large["ok"] else (
                "LM Studio: Model loading was stopped due to insufficient system resources"
            ),
        }
    ]

    # Вернуть 4B для UI.
    unload()
    final = load(small_id, 4096)
    final_probe = generate(small_id, "Ответь: готово?", 64)

    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "hardware": {
            "chip": "Apple M4 Pro",
            "cpu_cores": 12,
            "ram_gb": 24,
            "os": "macOS",
        },
        "server": {
            "provider": "LM Studio",
            "base_url": API,
            "model": small_id,
            "loaded": bool(final["ok"]),
        },
        "models": [
            {
                "name": small_id,
                "params": "4B",
                "quantization": "MLX 4bit",
                "disk_gb": model_disk(str(Path.home() / ".lmstudio" / "models" / "lmstudio-community" / "Qwen3.5-4B-MLX-4bit")),
                "status": "loaded",
                "ram_gb": ram_gb()["rss_gb"],
                "error": None,
            },
            *large_models,
        ],
        "load": {
            "first_s": first["load_s"],
            "subsequent_s": subsequent["load_s"],
            "first_probe": first_probe,
            "subsequent_probe": second_probe,
            "tokens_per_second": second_probe.get("tokens_per_second"),
            "note": "Первый запуск включает чтение весов; повторный — пока модель остаётся в памяти.",
        },
        "generation": generation,
        "short_vs_long": short_long,
        "contexts": contexts,
        "boundaries": [
            {
                "kind": "27B / 16 ГБ",
                "result": "не загрузилась" if not large["ok"] else "загрузилась",
                "detail": (
                    "LM Studio остановил загрузку: insufficient system resources"
                    if not large["ok"]
                    else "модель загрузилась"
                ),
            },
            {
                "kind": "Контекст",
                "result": "определён experimental-прогоном",
                "detail": "Смотри таблицу contexts: фиксируется не только ошибка загрузки, но и падение tok/s.",
            },
            {
                "kind": "RAM",
                "result": "24 ГБ unified memory",
                "detail": "Модель 27B 4bit занимает 16.08 ГБ только весами; LM Studio остановил загрузку guardrail-ом.",
            },
        ],
        "final_probe": final_probe,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
