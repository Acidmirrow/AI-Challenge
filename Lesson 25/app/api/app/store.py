"""SQLite-хранилище диалогов и памяти задачи урока 25."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json(value: Any) -> str:
    return json.dumps(value or [], ensure_ascii=False)


def _loads(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, ValueError):
        return default


class ChatStore:
    """История диалога и рабочая память задачи в одном SQLite-файле."""

    def __init__(self, path: str | Path = "/srv/data/chat.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    goal TEXT NOT NULL DEFAULT '',
                    constraints TEXT NOT NULL DEFAULT '',
                    clarified TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    restored_query TEXT NOT NULL DEFAULT '',
                    sources TEXT NOT NULL DEFAULT '[]',
                    quotes TEXT NOT NULL DEFAULT '[]',
                    retrieval TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_session
                    ON messages(session_id, id);
                """
            )

    def create_session(
        self,
        *,
        title: str = "Новый диалог",
        goal: str = "",
        constraints: str = "",
    ) -> dict[str, Any]:
        session_id = uuid.uuid4().hex[:16]
        now = _now()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO sessions(id, title, goal, constraints, clarified, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, '[]', ?, ?)",
                (session_id, title[:180], goal[:1000], constraints[:1000], now, now),
            )
        return self.get_session(session_id) or {}

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "title": row["title"],
            "goal": row["goal"],
            "constraints": row["constraints"],
            "clarified": _loads(row["clarified"], []),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_sessions(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, goal, constraints, clarified, created_at, updated_at "
                "FROM sessions ORDER BY updated_at DESC LIMIT ?",
                (max(1, min(limit, 100)),),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "goal": row["goal"],
                "constraints": row["constraints"],
                "clarified": _loads(row["clarified"], []),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def messages(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "role": row["role"],
                "content": row["content"],
                "restored_query": row["restored_query"],
                "sources": _loads(row["sources"], []),
                "quotes": _loads(row["quotes"], []),
                "retrieval": _loads(row["retrieval"], {}),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        restored_query: str = "",
        sources: list[dict[str, Any]] | None = None,
        quotes: list[dict[str, Any]] | None = None,
        retrieval: dict[str, Any] | None = None,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO messages(session_id, role, content, restored_query, "
                "sources, quotes, retrieval, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    role,
                    content[:20_000],
                    restored_query[:4_000],
                    _json(sources),
                    _json(quotes),
                    json.dumps(retrieval or {}, ensure_ascii=False)[:20_000],
                    _now(),
                ),
            )
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?", (_now(), session_id)
            )

    def update_memory(
        self,
        session_id: str,
        *,
        goal: str | None = None,
        constraints: str | None = None,
        clarified: str | None = None,
    ) -> dict[str, Any] | None:
        current = self.get_session(session_id)
        if current is None:
            return None
        next_goal = (goal if goal is not None else current["goal"]).strip()[:1000]
        next_constraints = (
            constraints if constraints is not None else current["constraints"]
        ).strip()[:1000]
        items = list(current["clarified"])
        if clarified and clarified not in items:
            items.append(clarified[:500])
        items = items[-12:]
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET goal = ?, constraints = ?, clarified = ?, updated_at = ? "
                "WHERE id = ?",
                (next_goal, next_constraints, _json(items), _now(), session_id),
            )
        return self.get_session(session_id)

    def count_sessions(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
