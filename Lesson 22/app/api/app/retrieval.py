"""Поиск по локальному индексу урока 22."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any

from .chunking import Chunk, build_chunks
from .corpus import Document, corpus_stats, load_documents
from .embedding import DEFAULT_DIM, cosine, embed_many, embed_text
from .questions import ControlQuestion

DEFAULT_TOP_K = 5
MAX_TOP_K = 20


def _embedding_text(chunk: Chunk) -> str:
    return f"{chunk.title}\n{chunk.section}\n{chunk.text}"


def _public_chunk(chunk: Chunk, score: float) -> dict[str, Any]:
    return {
        "score": round(score, 5),
        "chunk_id": chunk.chunk_id,
        "source": chunk.source,
        "title": chunk.title,
        "section": chunk.section,
        "text": chunk.text,
        "preview": chunk.text[:420].replace("\n", " "),
        "size": chunk.size,
        "has_heading": chunk.has_heading,
        "kind": chunk.kind,
    }


class RetrievalIndex:
    """Структурный индекс: чанки и их локальные эмбеддинги в памяти."""

    def __init__(self, documents: list[Document], dim: int = DEFAULT_DIM) -> None:
        if not documents:
            raise RuntimeError("Корпус пуст: добавьте документы в Lesson 22/app/api/corpus")
        self.documents = documents
        self.dim = dim
        started = time.perf_counter()
        _fixed, self.chunks, comparison = build_chunks(documents)
        self.vectors = embed_many((_embedding_text(chunk) for chunk in self.chunks), dim)
        # Заголовки без текста дают высокий косинус на коротких запросах, но
        # бесполезны как контекст. В поиск идут только содержательные чанки.
        searchable = [
            (chunk, vector)
            for chunk, vector in zip(self.chunks, self.vectors)
            if chunk.size >= 180
        ]
        self.search_chunks = [chunk for chunk, _ in searchable]
        self.search_vectors = [vector for _, vector in searchable]
        self.built_at = datetime.now(timezone.utc).isoformat()
        self.build_ms = int((time.perf_counter() - started) * 1000)
        self.comparison = comparison

    def search(self, query: str, top_k: int = DEFAULT_TOP_K) -> list[dict[str, Any]]:
        top_k = max(1, min(int(top_k), MAX_TOP_K))
        query_vector = embed_text(query, self.dim)
        scored = [
            (cosine(query_vector, vector), chunk)
            for chunk, vector in zip(self.search_chunks, self.search_vectors)
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        return [_public_chunk(chunk, score) for score, chunk in scored[:top_k]]

    def status(self) -> dict[str, Any]:
        return {
            "corpus": corpus_stats(self.documents),
            "chunks": len(self.chunks),
            "searchable_chunks": len(self.search_chunks),
            "embedding_dim": self.dim,
            "built_at": self.built_at,
            "build_ms": self.build_ms,
        }


_lock = threading.Lock()
_index: RetrievalIndex | None = None


def get_index(force: bool = False) -> RetrievalIndex:
    global _index
    with _lock:
        if force or _index is None:
            _index = RetrievalIndex(load_documents())
        return _index


def reset_index() -> None:
    global _index
    with _lock:
        _index = None


def _term_matches(text: str, term: str) -> bool:
    return term.lower() in text.lower()


def evaluate_retrieval(
    question: ControlQuestion,
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Проверить, попал ли нужный чанк в выдачу и на каком месте."""
    expected = [item for item in results if item.get("source") == question.source]
    matched: list[dict[str, Any]] = []
    for item in expected:
        haystack = f"{item.get('section', '')}\n{item.get('text', '')}"
        hits = [term for term in question.terms if _term_matches(haystack, term)]
        if len(hits) >= question.min_hits:
            matched.append({**item, "matched_terms": hits})
    rank = None
    if matched:
        first = matched[0]
        rank = next(
            (index for index, item in enumerate(results, start=1) if item["chunk_id"] == first["chunk_id"]),
            None,
        )
    return {
        "expected_source": question.source,
        "expected_section": question.section,
        "hit": bool(matched),
        "rank": rank,
        "matched_terms": matched[0].get("matched_terms", []) if matched else [],
        "matched_chunk_id": matched[0].get("chunk_id") if matched else None,
        "candidates": len(results),
    }


def answer_score(question: ControlQuestion, answer: str) -> dict[str, Any]:
    """Детерминированная проверка ответа по ключевым терминам."""
    text = answer or ""
    lowered = text.lower()
    matched = [term for term in question.terms if _term_matches(text, term)]
    refusal_markers = (
        "в предоставленных фрагментах нет",
        "нет определения",
        "нет описания",
        "не указан",
        "не удалось найти",
        "нет сведений",
        "ответа нет",
    )
    refused = not matched and (
        any(marker in lowered for marker in refusal_markers)
        or "в предоставленных фрагментах" in lowered
    )
    return {
        "correct": not refused and len(matched) >= question.min_hits,
        "refused": refused,
        "matched_terms": matched,
        "missing_terms": [term for term in question.terms if term not in matched],
        "required": question.min_hits,
    }
