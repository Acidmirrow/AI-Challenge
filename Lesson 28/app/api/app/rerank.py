"""Эвристический реранкер и порог отсечения для урока 25."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .lexical import tokenize


@dataclass(frozen=True)
class Candidate:
    chunk: Any
    vector_score: float
    lexical_score: float
    combined_score: float
    overlap: float
    matched_terms: tuple[str, ...]

    def public(self) -> dict[str, Any]:
        return {
            "chunk": self.chunk,
            "vector_score": round(self.vector_score, 5),
            "lexical_score": round(self.lexical_score, 5),
            "combined_score": round(self.combined_score, 5),
            "overlap": round(self.overlap, 3),
            "matched_terms": list(self.matched_terms),
        }


def _overlap(query: str, text: str) -> tuple[float, tuple[str, ...]]:
    query_tokens = set(tokenize(query))
    if not query_tokens:
        return 0.0, ()
    text_tokens = set(tokenize(text))
    matched = tuple(sorted(query_tokens & text_tokens))
    return len(matched) / len(query_tokens), matched


def rerank(
    query: str,
    rows: list[tuple[Any, float, float, tuple[str, ...]]],
    *,
    threshold: float,
    top_k: int,
    use_filter: bool = True,
) -> list[Candidate]:
    """Смешать нормализованный cosine, BM25 и точное пересечение слов.

    `rows` — (chunk, vector_score, lexical_score, matched_terms) без
    нормализации BM25. Это намеренно эвристика, а не отдельная нейросетевая
    cross-encoder-модель: результат воспроизводим и не требует второго LLM.
    """
    if not rows:
        return []
    max_lexical = max((row[2] for row in rows), default=0.0)
    candidates: list[Candidate] = []
    for chunk, vector_score, lexical_score, matched_terms in rows:
        overlap, _ = _overlap(query, f"{chunk.section}\n{chunk.text}")
        vector_part = max(0.0, min(1.0, float(vector_score)))
        lexical_part = (
            max(0.0, min(1.0, lexical_score / max_lexical))
            if max_lexical > 0
            else 0.0
        )
        combined = 0.55 * vector_part + 0.30 * lexical_part + 0.15 * overlap
        # Точный идентификатор (R0–R5, 19.102-77, MTTR, 2.0) — сигнал,
        # который векторный поиск часто размывает.
        if any(
            any(char.isdigit() for char in term)
            for term in matched_terms
        ):
            combined += 0.05
        combined = min(1.0, combined)
        candidates.append(
            Candidate(
                chunk=chunk,
                vector_score=float(vector_score),
                lexical_score=float(lexical_score),
                combined_score=combined,
                overlap=overlap,
                matched_terms=tuple(matched_terms),
            )
        )
    if use_filter:
        candidates = [
            item for item in candidates
            if item.combined_score >= threshold
        ]
    candidates.sort(
        key=lambda item: (
            -item.combined_score,
            -item.vector_score,
            item.chunk.chunk_id,
        )
    )
    return candidates[: max(1, int(top_k))]
