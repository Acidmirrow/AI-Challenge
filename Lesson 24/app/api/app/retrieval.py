"""Два индекса урока 24: vector, BM25, фильтр и гибридная выдача."""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .chunking import Chunk, build_chunks
from .corpus import Document, corpus_stats, load_documents
from .embedding import DEFAULT_DIM, cosine, embed_many, embed_text
from .lexical import BM25Index, tokenize
from .questions import ControlQuestion
from .rerank import rerank

DEFAULT_CANDIDATE_K = 12
DEFAULT_TOP_K = 5
DEFAULT_THRESHOLD = 0.27
MAX_CANDIDATE_K = 30
MAX_TOP_K = 12
MIN_SEARCHABLE_CHARS = 180


@dataclass(frozen=True)
class Variant:
    id: str
    label: str
    strategy: str
    use_lexical: bool
    use_filter: bool
    rewrite: bool = False


VARIANTS: tuple[Variant, ...] = (
    Variant("vector", "Только вектор", "structure", False, False),
    Variant("vector_filter", "Вектор + фильтр/реранк", "structure", False, True),
    Variant("hybrid", "Вектор + лексический · structure", "structure", True, True),
    Variant("rewrite", "Гибрид + переформулировка · structure", "structure", True, True, True),
    Variant("fixed", "Вектор + лексический · fixed", "fixed", True, True),
)
VARIANT_BY_ID = {variant.id: variant for variant in VARIANTS}


def _embedding_text(chunk: Chunk) -> str:
    return f"{chunk.title}\n{chunk.section}\n{chunk.text}"


def _public_chunk(
    chunk: Chunk,
    *,
    vector_score: float,
    lexical_score: float,
    combined_score: float,
    matched_terms: tuple[str, ...] = (),
) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "source": chunk.source,
        "title": chunk.title,
        "section": chunk.section,
        "text": chunk.text,
        "preview": chunk.text[:420].replace("\n", " "),
        "size": chunk.size,
        "has_heading": chunk.has_heading,
        "kind": chunk.kind,
        "score": round(combined_score, 5),
        "vector_score": round(vector_score, 5),
        "lexical_score": round(lexical_score, 5),
        "combined_score": round(combined_score, 5),
        "matched_terms": list(matched_terms),
    }


class RetrievalIndex:
    """Один вариант индекса: fixed или structure."""

    def __init__(self, chunks: list[Chunk], strategy: str, dim: int = DEFAULT_DIM) -> None:
        if not chunks:
            raise RuntimeError(f"Нет чанков для стратегии {strategy}")
        self.strategy = strategy
        self.chunks = chunks
        self.dim = dim
        searchable = [chunk for chunk in chunks if chunk.size >= MIN_SEARCHABLE_CHARS]
        self.search_chunks = searchable
        self.vectors = embed_many((_embedding_text(chunk) for chunk in searchable), dim)
        self.bm25 = BM25Index([_embedding_text(chunk) for chunk in searchable])
        self.built_at = datetime.now(timezone.utc).isoformat()
        self.build_ms = 0

    def _vector_scores(self, query: str) -> list[tuple[Chunk, float]]:
        if not tokenize(query):
            return []
        query_vector = embed_text(query, self.dim)
        scored = [
            (chunk, cosine(query_vector, vector))
            for chunk, vector in zip(self.search_chunks, self.vectors)
        ]
        scored.sort(key=lambda item: (-item[1], item[0].chunk_id))
        return scored

    def search_vector(self, query: str, top_n: int = DEFAULT_TOP_K) -> list[dict[str, Any]]:
        top_n = max(1, min(int(top_n), MAX_CANDIDATE_K))
        return [
            _public_chunk(
                chunk,
                vector_score=score,
                lexical_score=0.0,
                combined_score=max(0.0, score),
            )
            for chunk, score in self._vector_scores(query)[:top_n]
        ]

    def search_lexical(self, query: str, top_n: int = DEFAULT_CANDIDATE_K) -> list[dict[str, Any]]:
        top_n = max(1, min(int(top_n), MAX_CANDIDATE_K))
        rows = []
        for hit in self.bm25.search(query, top_n):
            chunk = self.search_chunks[hit.index]
            rows.append(
                _public_chunk(
                    chunk,
                    vector_score=0.0,
                    lexical_score=hit.score,
                    combined_score=0.0,
                    matched_terms=hit.matched_terms,
                )
            )
        return rows

    def search_variant(
        self,
        query: str,
        variant: Variant,
        *,
        candidate_k: int = DEFAULT_CANDIDATE_K,
        top_k: int = DEFAULT_TOP_K,
        threshold: float = DEFAULT_THRESHOLD,
    ) -> dict[str, Any]:
        candidate_k = max(1, min(int(candidate_k), MAX_CANDIDATE_K))
        top_k = max(1, min(int(top_k), MAX_TOP_K))
        vector_hits = self._vector_scores(query)[:candidate_k]
        vector_map = {chunk.chunk_id: score for chunk, score in vector_hits}
        lexical_map: dict[str, float] = {}
        lexical_terms: dict[str, tuple[str, ...]] = {}
        if variant.use_lexical:
            lexical_rows = self.search_lexical(query, candidate_k)
            for item in lexical_rows:
                lexical_map[item["chunk_id"]] = float(item["lexical_score"])
                lexical_terms[item["chunk_id"]] = tuple(item.get("matched_terms") or ())

        chunk_map = {chunk.chunk_id: chunk for chunk, _ in vector_hits}
        if variant.use_lexical:
            for chunk in self.search_chunks:
                if chunk.chunk_id in lexical_map:
                    chunk_map[chunk.chunk_id] = chunk

        rows = [
            (
                chunk,
                vector_map.get(chunk.chunk_id, 0.0),
                lexical_map.get(chunk.chunk_id, 0.0),
                lexical_terms.get(chunk.chunk_id, ()),
            )
            for chunk in chunk_map.values()
        ]
        if not variant.use_lexical and not variant.use_filter:
            # «Только вектор» не должен незаметно превращаться в реранкер.
            results = [
                _public_chunk(
                    chunk,
                    vector_score=score,
                    lexical_score=0.0,
                    combined_score=max(0.0, score),
                )
                for chunk, score in vector_hits[:top_k]
            ]
            return {
                "variant": variant.id,
                "label": variant.label,
                "strategy": self.strategy,
                "query": query,
                "candidate_k": candidate_k,
                "top_k": top_k,
                "threshold": threshold,
                "candidates_before": len(vector_hits),
                "candidates_after": len(results),
                "results": results,
            }
        ranked = rerank(
            query,
            rows,
            threshold=threshold,
            top_k=top_k,
            use_filter=variant.use_filter,
        )
        results = [
            _public_chunk(
                item.chunk,
                vector_score=item.vector_score,
                lexical_score=item.lexical_score,
                combined_score=item.combined_score,
                matched_terms=item.matched_terms,
            )
            for item in ranked
        ]
        return {
            "variant": variant.id,
            "label": variant.label,
            "strategy": self.strategy,
            "query": query,
            "candidate_k": candidate_k,
            "top_k": top_k,
            "threshold": threshold,
            "candidates_before": len(rows),
            "candidates_after": len(results),
            "results": results,
        }

    def status(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy,
            "chunks": len(self.chunks),
            "searchable_chunks": len(self.search_chunks),
            "embedding_dim": self.dim,
            "lexical": self.bm25.status(),
            "built_at": self.built_at,
        }


class IndexBundle:
    """Оба индекса Дня 21: fixed и structure."""

    def __init__(self, documents: list[Document], dim: int = DEFAULT_DIM) -> None:
        if not documents:
            raise RuntimeError("Корпус пуст: добавьте документы в Lesson 24/app/api/corpus")
        self.documents = documents
        self.dim = dim
        started = time.perf_counter()
        fixed_chunks, structure_chunks, comparison = build_chunks(documents)
        self.fixed = RetrievalIndex(fixed_chunks, "fixed", dim)
        self.structure = RetrievalIndex(structure_chunks, "structure", dim)
        self.built_at = datetime.now(timezone.utc).isoformat()
        self.build_ms = int((time.perf_counter() - started) * 1000)
        self.comparison = comparison

    def get(self, strategy: str) -> RetrievalIndex:
        if strategy == "fixed":
            return self.fixed
        if strategy == "structure":
            return self.structure
        raise ValueError(f"Неизвестная стратегия: {strategy}")

    def search_variant(
        self,
        query: str,
        variant_id: str,
        *,
        candidate_k: int = DEFAULT_CANDIDATE_K,
        top_k: int = DEFAULT_TOP_K,
        threshold: float = DEFAULT_THRESHOLD,
    ) -> dict[str, Any]:
        variant = VARIANT_BY_ID.get(variant_id)
        if variant is None:
            raise ValueError(f"Неизвестный вариант: {variant_id}")
        return self.get(variant.strategy).search_variant(
            query,
            variant,
            candidate_k=candidate_k,
            top_k=top_k,
            threshold=threshold,
        )

    def status(self) -> dict[str, Any]:
        return {
            "corpus": corpus_stats(self.documents),
            "fixed": self.fixed.status(),
            "structure": self.structure.status(),
            "chunking": self.comparison,
            "variants": [
                {
                    "id": variant.id,
                    "label": variant.label,
                    "strategy": variant.strategy,
                    "use_lexical": variant.use_lexical,
                    "use_filter": variant.use_filter,
                    "rewrite": variant.rewrite,
                }
                for variant in VARIANTS
            ],
            "defaults": {
                "candidate_k": DEFAULT_CANDIDATE_K,
                "top_k": DEFAULT_TOP_K,
                "threshold": DEFAULT_THRESHOLD,
            },
        }


_lock = threading.Lock()
_bundle: IndexBundle | None = None


def get_bundle(force: bool = False) -> IndexBundle:
    global _bundle
    with _lock:
        if force or _bundle is None:
            _bundle = IndexBundle(load_documents())
        return _bundle


def reset_bundle() -> None:
    global _bundle
    with _lock:
        _bundle = None


def _normalize_match(text: str) -> str:
    """Убрать markdown-разметку, чтобы **R0** и R0 считались одним фактом."""
    value = text.lower().replace("*", "").replace("`", "")
    return " ".join(value.split())


def _term_matches(text: str, term: str) -> bool:
    return _normalize_match(term) in _normalize_match(text)


def _section_matches(expected: str, actual: str) -> bool:
    """Сверить ожидаемый раздел с секцией чанка без ложных TOC-попаданий."""
    expected_text = _normalize_match(expected)
    actual_text = _normalize_match(actual)
    if not expected_text:
        return True
    if expected_text in actual_text or actual_text in expected_text:
        return True
    expected_words = [
        word
        for word in tokenize(expected_text)
        if len(word) > 1 and not word.isdigit()
    ]
    if len(expected_words) < 2:
        return False
    actual_tokens = set(tokenize(actual_text))
    return all(word[:6] in actual_tokens for word in expected_words[:2])


def evaluate_retrieval(
    question: ControlQuestion,
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Найти ожидаемый чанк и посчитать мусорные чанки в контексте."""
    relevant: list[dict[str, Any]] = []
    for item in results:
        if item.get("source") != question.source:
            continue
        section_matches = _section_matches(
            question.section, str(item.get("section") or "")
        )
        haystack = f"{item.get('section', '')}\n{item.get('text', '')}"
        hits = [term for term in question.terms if _term_matches(haystack, term)]
        if len(hits) >= question.min_hits:
            relevant.append(
                {**item, "matched_terms": hits, "section_matches": section_matches}
            )
    rank = None
    if relevant:
        first = relevant[0]
        rank = next(
            (
                number
                for number, item in enumerate(results, start=1)
                if item["chunk_id"] == first["chunk_id"]
            ),
            None,
        )
    return {
        "expected_source": question.source,
        "expected_section": question.section,
        "hit": bool(relevant),
        "rank": rank,
        "matched_terms": relevant[0].get("matched_terms", []) if relevant else [],
        "section_matches": relevant[0].get("section_matches") if relevant else None,
        "matched_chunk_id": relevant[0].get("chunk_id") if relevant else None,
        "candidates": len(results),
        "relevant": len(relevant),
        "junk": max(0, len(results) - len(relevant)),
    }


def answer_score(
    question: ControlQuestion,
    answer: str,
    *,
    context: str | None = None,
) -> dict[str, Any]:
    """Детерминированная проверка ответа и его заземления в контексте."""
    text = answer or ""
    lowered = text.lower()
    matched = [term for term in question.terms if _term_matches(text, term)]
    context_matched = (
        [term for term in question.terms if _term_matches(context or "", term)]
        if context is not None
        else matched
    )
    refusal_markers = (
        "в предоставленных фрагментах нет",
        "в предоставленных фрагментах ответа нет",
        "нет определения",
        "нет описания",
        "не удалось найти",
        "нет сведений",
        "ответа нет",
        "отсутств",
    )
    # Нельзя определять отказ по всему тексту: «не указан» может встретиться
    # в нормальном ответе. Явные маркеры + отрицание в первом предложении.
    refused = any(marker in lowered for marker in refusal_markers)
    first_sentence = re.split(r"[.!?]\s", lowered, maxsplit=1)[0].strip()
    if first_sentence.startswith("в предоставленных фрагментах") and (
        "нет" in first_sentence or "отсутств" in first_sentence
    ):
        refused = True
    return {
        "correct": (
            not refused
            and len(matched) >= question.min_hits
            and len(context_matched) >= question.min_hits
        ),
        "refused": refused,
        "matched_terms": matched,
        "context_matched_terms": context_matched,
        "missing_terms": [term for term in question.terms if term not in matched],
        "required": question.min_hits,
    }
