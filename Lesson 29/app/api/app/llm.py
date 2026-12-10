"""Минимальные типы модели для импорта RAG в уроке 29."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LLMAnswer:
    text: str
    elapsed_ms: int = 0
    usage: dict[str, Any] = field(default_factory=dict)


class LLMError(Exception):
    def __init__(self, message: str, status: int = 500) -> None:
        super().__init__(message)
        self.status = status
