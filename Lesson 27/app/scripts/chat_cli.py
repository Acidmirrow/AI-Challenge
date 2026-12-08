"""CLI-интеграция урока 27: потоковый чат с локальной LM Studio.

    python3 "Lesson 27/app/scripts/chat_cli.py" "Объясни, что такое health-check"
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

API = "http://127.0.0.1:1234"
MODEL = "qwen/qwen3.5-4b"


def models() -> list[str]:
    request = urllib.request.Request(
        f"{API}/v1/models", headers={"Authorization": "Bearer lm-studio"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        data = json.loads(response.read().decode())
    return [
        str(item.get("id"))
        for item in data.get("data") or []
        if "embed" not in str(item.get("id", "")).lower()
    ]


def ask(prompt: str, model: str) -> None:
    body = json.dumps(
        {
            "model": model,
            "input": prompt,
            "stream": True,
            "reasoning": "off",
            "max_output_tokens": 512,
            "temperature": 0.2,
        },
        ensure_ascii=False,
    ).encode()
    request = urllib.request.Request(
        f"{API}/api/v1/chat",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer lm-studio"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            event = ""
            for raw in response:
                line = raw.decode(errors="replace").strip()
                if not line:
                    continue
                if line.startswith("event:"):
                    event = line[6:].strip()
                    continue
                if not line.startswith("data:"):
                    continue
                payload = json.loads(line[5:].strip())
                if event == "message.delta":
                    print(payload.get("content", ""), end="", flush=True)
                elif event == "model_load.start":
                    print("[загрузка модели...]", file=sys.stderr, end=" ", flush=True)
                elif event == "model_load.end":
                    print("[модель загружена]", file=sys.stderr, end=" ", flush=True)
                elif event == "error":
                    print(f"\n[ошибка] {payload}", file=sys.stderr)
                    return
                elif event == "chat.end":
                    stats = (payload.get("result") or {}).get("stats") or {}
                    print(
                        f"\n[{stats.get('total_output_tokens', 0)} токенов, "
                        f"{round(float(stats.get('tokens_per_second') or 0), 1)} ток/с]"
                    )
                    return
    except KeyboardInterrupt:
        print("\n[остановлено пользователем]", file=sys.stderr)
    except urllib.error.HTTPError as exc:
        print(f"\n[HTTP {exc.code}] {exc.read().decode(errors='replace')}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001
        print(f"\n[соединение оборвалось] {exc}", file=sys.stderr)


def main() -> int:
    try:
        available = models()
    except Exception as exc:  # noqa: BLE001
        print(f"LM Studio недоступен: {exc}", file=sys.stderr)
        return 1
    model = MODEL if MODEL in available else (available[0] if available else MODEL)
    prompt = " ".join(sys.argv[1:]).strip()
    if not prompt:
        prompt = input("Вы: ").strip()
    if not prompt:
        return 1
    ask(prompt, model)
    return 0


if __name__ == "__main__":
    sys.exit(main())
