"""SQLite-хранилище индексов урока 21."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .chunking import Chunk
from .embedding import cosine

STRATEGIES = ("fixed", "structure")


def data_dir() -> Path:
    return Path(os.getenv("LESSON21_DATA_DIR", "/srv/data"))


def db_path(strategy: str) -> Path:
    return data_dir() / f"index_{strategy}.sqlite3"


def summary_path(strategy: str) -> Path:
    return data_dir() / f"index_{strategy}.json"


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chunk_id TEXT NOT NULL UNIQUE,
            source TEXT NOT NULL,
            title TEXT NOT NULL,
            section TEXT NOT NULL,
            text TEXT NOT NULL,
            start INTEGER NOT NULL,
            end INTEGER NOT NULL,
            size INTEGER NOT NULL,
            has_heading INTEGER NOT NULL,
            kind TEXT NOT NULL,
            embedding_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )
    return connection


def save_index(
    strategy: str,
    chunks: list[Chunk],
    embeddings: list[list[float]],
    stats: dict[str, Any],
    corpus: dict[str, Any],
) -> dict[str, Any]:
    if len(chunks) != len(embeddings):
        raise ValueError("Количество чанков и эмбеддингов не совпадает")
    path = db_path(strategy)
    with closing(_connect(path)) as connection:
        connection.execute("DELETE FROM chunks")
        connection.execute("DELETE FROM meta")
        for chunk, vector in zip(chunks, embeddings):
            connection.execute(
                """
                INSERT INTO chunks
                    (chunk_id, source, title, section, text, start, end, size,
                     has_heading, kind, embedding_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chunk.chunk_id,
                    chunk.source,
                    chunk.title,
                    chunk.section,
                    chunk.text,
                    chunk.start,
                    chunk.end,
                    chunk.size,
                    int(chunk.has_heading),
                    chunk.kind,
                    json.dumps(vector),
                ),
            )
        built_at = datetime.now(timezone.utc).isoformat()
        payload = {
            "strategy": strategy,
            "built_at": built_at,
            "chunks": len(chunks),
            "stats": stats,
            "corpus": corpus,
            "db_path": str(path),
            "summary_path": str(summary_path(strategy)),
            "embedding_dim": len(embeddings[0]) if embeddings else 0,
        }
        connection.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            ("summary", json.dumps(payload, ensure_ascii=False)),
        )
        connection.commit()
    summary_path(strategy).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload


def read_summary(strategy: str) -> dict[str, Any] | None:
    if not db_path(strategy).exists():
        return None
    with closing(_connect(db_path(strategy))) as connection:
        row = connection.execute(
            "SELECT value FROM meta WHERE key = 'summary'"
        ).fetchone()
    if not row:
        return None
    return json.loads(row["value"])


def has_index(strategy: str) -> bool:
    return db_path(strategy).exists() and read_summary(strategy) is not None


def read_chunks(strategy: str, limit: int = 50) -> list[dict[str, Any]]:
    if not db_path(strategy).exists():
        return []
    limit = max(1, min(int(limit), 5000))
    with closing(_connect(db_path(strategy))) as connection:
        rows = connection.execute(
            """
            SELECT chunk_id, source, title, section, text, start, end, size,
                   has_heading, kind
            FROM chunks ORDER BY id ASC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        {
            **dict(row),
            "has_heading": bool(row["has_heading"]),
            "preview": row["text"][:280].replace("\n", " "),
        }
        for row in rows
    ]


def search(strategy: str, query_vector: list[float], top_k: int = 5) -> list[dict[str, Any]]:
    if not db_path(strategy).exists():
        return []
    top_k = max(1, min(int(top_k), 20))
    with closing(_connect(db_path(strategy))) as connection:
        rows = connection.execute(
            """
            SELECT chunk_id, source, title, section, text, size, kind,
                   has_heading, embedding_json
            FROM chunks
            """
        ).fetchall()
    scored: list[tuple[float, sqlite3.Row]] = []
    for row in rows:
        vector = json.loads(row["embedding_json"])
        scored.append((cosine(query_vector, vector), row))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        {
            "score": round(score, 5),
            "chunk_id": row["chunk_id"],
            "source": row["source"],
            "title": row["title"],
            "section": row["section"],
            "text": row["text"],
            "size": row["size"],
            "kind": row["kind"],
            "has_heading": bool(row["has_heading"]),
        }
        for score, row in scored[:top_k]
    ]


def index_status() -> dict[str, Any]:
    summaries = {strategy: read_summary(strategy) for strategy in STRATEGIES}
    return {
        "data_dir": str(data_dir()),
        "indexes": summaries,
        "ready": all(summaries.values()),
    }
