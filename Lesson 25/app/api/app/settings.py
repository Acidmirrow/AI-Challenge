"""Настройки урока 25: локальный корпус, модель и OpenAI-совместимый провайдер."""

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
        Path(os.getenv("LESSON25_APP_CONFIG", "/srv/config/app.properties")),
        Path(os.getenv("LESSON25_SECRETS_CONFIG", "/srv/config/secrets.properties")),
    ):
        merged.update(_properties(path))
    return merged


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    base_url: str
    api_key: str
    session_id: str
    timeout_s: float
    corpus_dir: Path
    db_path: Path

    @classmethod
    def load(cls) -> "Settings":
        props = _load_properties()
        provider = (
            os.getenv("LESSON25_PROVIDER")
            or props.get("provider")
            or "opencode-go"
        ).strip()
        model = (
            os.getenv("LESSON25_MODEL")
            or props.get("model")
            or DEFAULT_MODELS.get(provider, "deepseek-v4.1-flash")
        ).strip()
        base_url = (
            os.getenv("LESSON25_BASE_URL")
            or props.get(f"{provider.replace('-', '_')}_base_url")
            or DEFAULT_BASE_URLS.get(provider, "")
        ).strip()
        api_key = (
            os.getenv("LESSON25_API_KEY")
            or props.get(f"{provider.replace('-', '_')}_api_key")
            or props.get("api_key")
            or ""
        ).strip()
        session_id = (
            os.getenv("LESSON25_SESSION_ID")
            or props.get("opencode_go_session_id")
            or "ai-challenge-lesson-25"
        )
        return cls(
            provider=provider,
            model=model,
            base_url=base_url,
            api_key=api_key,
            session_id=session_id,
            timeout_s=float(os.getenv("LESSON25_HTTP_TIMEOUT", props.get("http_timeout_s", "180"))),
            corpus_dir=Path(os.getenv("LESSON25_CORPUS_DIR", "/srv/corpus")),
            db_path=Path(os.getenv("LESSON25_DB_PATH", "/srv/data/chat.db")),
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
            "db_path": str(self.db_path),
        }
