"""Настройки урока 29: локальные варианты модели и данные замеров."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.getenv(f"LESSON29_{name}", default).strip()


@dataclass(frozen=True)
class Settings:
    local_base_url: str
    local_api_key: str
    local_timeout_s: float
    corpus_dir: Path
    data_dir: Path

    @classmethod
    def load(cls) -> "Settings":
        return cls(
            local_base_url=(
                _env("LOCAL_BASE_URL") or "http://host.docker.internal:1234/v1"
            ).rstrip("/"),
            local_api_key=_env("LOCAL_API_KEY") or "lm-studio",
            local_timeout_s=float(_env("LOCAL_TIMEOUT") or "180"),
            corpus_dir=Path(_env("CORPUS_DIR") or "/srv/corpus"),
            data_dir=Path(_env("DATA_DIR") or "/srv/data"),
        )

    def public(self) -> dict[str, object]:
        return {
            "base_url": self.local_base_url,
            "context_length": 8192,
            "corpus_dir": str(self.corpus_dir),
        }
