"""Настройки урока 28: локальный RAG, LM Studio и облачный baseline."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BASE_URLS = {
    "opencode-go": "https://opencode.ai/zen/go/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "openai": "https://api.openai.com/v1",
}
DEFAULT_MODELS = {
    "opencode-go": "deepseek-v4.1-flash",
    "deepseek": "deepseek-chat",
    "openai": "gpt-4.1-mini",
}


def _properties(path: Path) -> dict[str, str]:
    """Минимальный key=value-парсер без секретов в коде."""
    data: dict[str, str] = {}
    if not path.is_file():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line[0] in "#!":
            continue
        match = re.match(r"^([^=:\s]+)\s*[=:]?\s*(.*)$", line)
        if not match:
            continue
        key = re.sub(r"[.\-\s]+", "_", match.group(1).strip()).lower()
        value = match.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        data[key] = value
    return data


def _load_properties() -> dict[str, str]:
    merged: dict[str, str] = {}
    for path in (
        Path(os.getenv("LESSON28_APP_CONFIG", "/srv/config/app.properties")),
        Path(os.getenv("LESSON28_SECRETS_CONFIG", "/srv/config/secrets.properties")),
    ):
        merged.update(_properties(path))
    return merged


def _env(name: str, default: str = "") -> str:
    return os.getenv(f"LESSON28_{name}", default).strip()


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    base_url: str
    api_key: str
    session_id: str
    timeout_s: float
    corpus_dir: Path
    local_base_url: str
    local_model: str
    local_timeout_s: float
    local_context_length: int
    local_api_key: str

    @classmethod
    def load(cls) -> "Settings":
        props = _load_properties()
        provider = (_env("PROVIDER") or props.get("provider") or "opencode-go").strip()
        model = (
            _env("MODEL")
            or props.get("model")
            or DEFAULT_MODELS.get(provider, "deepseek-v4.1-flash")
        ).strip()
        base_url = (
            _env("BASE_URL")
            or props.get(f"{provider.replace('-', '_')}_base_url")
            or DEFAULT_BASE_URLS.get(provider, "")
        ).strip()
        api_key = (
            _env("API_KEY")
            or props.get(f"{provider.replace('-', '_')}_api_key")
            or props.get("api_key")
            or ""
        ).strip()
        session_id = (
            _env("SESSION_ID")
            or props.get("opencode_go_session_id")
            or "ai-challenge-lesson-28"
        )
        local_base_url = (
            _env("LOCAL_BASE_URL")
            or props.get("local_base_url")
            or "http://host.docker.internal:1234/v1"
        ).strip()
        return cls(
            provider=provider,
            model=model,
            base_url=base_url,
            api_key=api_key,
            session_id=session_id,
            timeout_s=float(_env("HTTP_TIMEOUT") or props.get("http_timeout_s") or "240"),
            corpus_dir=Path(_env("CORPUS_DIR") or "/srv/corpus"),
            local_base_url=local_base_url.rstrip("/"),
            local_model=(
                _env("LOCAL_MODEL") or props.get("local_model") or "qwen/qwen3.5-4b"
            ).strip(),
            local_timeout_s=float(
                _env("LOCAL_TIMEOUT") or props.get("local_timeout_s") or "180"
            ),
            local_context_length=int(
                _env("LOCAL_CONTEXT_LENGTH")
                or props.get("local_context_length")
                or "8192"
            ),
            local_api_key=_env("LOCAL_API_KEY") or props.get("local_api_key") or "lm-studio",
        )

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    def public(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "configured": self.configured,
            "corpus_dir": str(self.corpus_dir),
        }

    def local_public(self) -> dict[str, object]:
        return {
            "model": self.local_model,
            "base_url": self.local_base_url,
            "context_length": self.local_context_length,
            "configured": bool(self.local_base_url),
        }
