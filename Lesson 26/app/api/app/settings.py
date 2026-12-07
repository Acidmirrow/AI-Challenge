"""Настройки API урока 26: локальный OpenAI-совместимый сервер."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _properties(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip()
    return data


@dataclass(frozen=True)
class Settings:
    base_url: str
    model: str
    api_key: str
    timeout_s: float
    max_tokens: int
    temperature: float
    measurements_path: Path

    @classmethod
    def load(cls) -> "Settings":
        props = _properties(
            Path(os.getenv("LESSON26_APP_CONFIG", "/srv/config/app.properties"))
        )
        return cls(
            base_url=os.getenv(
                "LOCAL_LLM_BASE_URL",
                props.get("local.base_url", "http://host.docker.internal:1234/v1"),
            ).rstrip("/"),
            model=os.getenv("LOCAL_LLM_MODEL", props.get("local.model", "")),
            api_key=os.getenv("LOCAL_LLM_API_KEY", props.get("local.api_key", "lm-studio")),
            timeout_s=float(
                os.getenv("LOCAL_LLM_TIMEOUT", props.get("local.timeout_s", "600"))
            ),
            max_tokens=int(
                os.getenv("LOCAL_LLM_MAX_TOKENS", props.get("local.max_tokens", "512"))
            ),
            temperature=float(
                os.getenv("LOCAL_LLM_TEMPERATURE", props.get("local.temperature", "0.2"))
            ),
            measurements_path=Path(
                os.getenv(
                    "LESSON26_MEASUREMENTS",
                    props.get("measurements_path", "/srv/data/measurements.json"),
                )
            ),
        )

    def public(self) -> dict[str, object]:
        return {
            "base_url": self.base_url,
            "model": self.model or "auto",
            "timeout_s": self.timeout_s,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
        }
