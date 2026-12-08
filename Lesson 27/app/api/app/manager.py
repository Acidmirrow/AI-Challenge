"""Один активный stream на сессию и кооперативная отмена."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class GenerationBusy(RuntimeError):
    def __init__(self, active: "ActiveGeneration") -> None:
        super().__init__(
            f"В этой сессии уже идёт генерация {active.request_id}. "
            "Дождитесь её завершения или нажмите «Остановить»."
        )
        self.active = active


@dataclass
class ActiveGeneration:
    session_id: str
    request_id: str = field(default_factory=lambda: uuid4().hex[:12])
    started_at: str = field(default_factory=_now)
    cancelled: bool = False
    chunks: int = 0

    def as_dict(self) -> dict[str, object]:
        return {
            "session_id": self.session_id,
            "request_id": self.request_id,
            "started_at": self.started_at,
            "cancelled": self.cancelled,
            "chunks": self.chunks,
        }


class GenerationManager:
    def __init__(self) -> None:
        self._active: dict[str, ActiveGeneration] = {}

    def begin(self, session_id: str) -> ActiveGeneration:
        current = self._active.get(session_id)
        if current is not None:
            raise GenerationBusy(current)
        item = ActiveGeneration(session_id=session_id)
        self._active[session_id] = item
        return item

    def get(self, session_id: str) -> ActiveGeneration | None:
        return self._active.get(session_id)

    def finish(self, item: ActiveGeneration) -> None:
        if self._active.get(item.session_id) is item:
            self._active.pop(item.session_id, None)

    def cancel(self, session_id: str) -> ActiveGeneration | None:
        item = self._active.get(session_id)
        if item is not None:
            item.cancelled = True
        return item

    def active(self) -> list[dict[str, object]]:
        return [item.as_dict() for item in self._active.values()]
