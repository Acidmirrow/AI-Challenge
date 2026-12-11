"""Настройки урока 30: локальная модель и серверный облачный прокси."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BASE_URLS = {
    "opencode-go": "https://opencode.ai/zen/go/v1",
    "deepseek": "https://api.deepseek.com/v1",
}
DEFAULT_MODELS = {
    "opencode-go": "deepseek-v4.1-flash",
    "deepseek": "deepseek-chat",
}


def _properties(path: Path) -> dict[str, str]:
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


def _load() -> dict[str, str]:
    out: dict[str, str] = {}
    for path in (
        Path(os.getenv("LESSON30_APP_CONFIG", "/srv/config/app.properties")),
        Path(os.getenv("LESSON30_SECRETS_CONFIG", "/srv/config/secrets.properties")),
        Path(os.getenv("LESSON30_PRICING_CONFIG", "/srv/config/pricing.properties")),
    ):
        out.update(_properties(path))
    return out


def _env(name: str, default: str = "") -> str:
    return os.getenv(f"LESSON30_{name}", default).strip()


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    base_url: str
    api_key: str
    timeout_s: float
    local_base_url: str
    local_model: str
    local_timeout_s: float
    local_context_length: int
    local_api_key: str
    data_dir: Path
    price_in: float
    price_out: float

    @classmethod
    def load(cls) -> "Settings":
        p = _load()
        provider = (_env("PROVIDER") or p.get("provider") or "opencode-go").strip()
        model = (_env("MODEL") or p.get("model") or DEFAULT_MODELS.get(provider, "deepseek-v4.1-flash")).strip()
        base_url = (
            _env("BASE_URL")
            or p.get(f"{provider.replace('-', '_')}_base_url")
            or DEFAULT_BASE_URLS.get(provider, "")
        ).strip()
        cloud_key = (
            _env("API_KEY")
            or p.get(f"{provider.replace('-', '_')}_api_key")
            or p.get("api_key")
            or ""
        ).strip()
        local_url = (_env("LOCAL_BASE_URL") or p.get("local_base_url") or "http://host.docker.internal:1234/v1").strip()
        price_in = float(p.get("deepseek_flash_in") or p.get("deepseek-v4_pro_in") or "0.28")
        price_out = float(p.get("deepseek_flash_out") or p.get("deepseek-v4_pro_out") or "0.42")
        return cls(
            provider=provider,
            model=model,
            base_url=base_url,
            api_key=cloud_key,
            timeout_s=float(_env("HTTP_TIMEOUT") or p.get("http_timeout_s") or "180"),
            local_base_url=local_url.rstrip("/"),
            local_model=(_env("LOCAL_MODEL") or p.get("local_model") or "qwen/qwen3.5-4b").strip(),
            local_timeout_s=float(_env("LOCAL_TIMEOUT") or p.get("local_timeout_s") or "120"),
            local_context_length=int(_env("LOCAL_CONTEXT_LENGTH") or p.get("local_context_length") or "8192"),
            local_api_key=_env("LOCAL_API_KEY") or p.get("local_api_key") or "lm-studio",
            data_dir=Path(_env("DATA_DIR") or "/srv/data"),
            price_in=price_in,
            price_out=price_out,
        )

    @property
    def cloud_configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    def public(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "configured": self.cloud_configured,
        }

    def local_public(self) -> dict[str, object]:
        return {
            "model": self.local_model,
            "base_url": self.local_base_url,
            "context_length": self.local_context_length,
            "configured": bool(self.local_base_url),
        }
