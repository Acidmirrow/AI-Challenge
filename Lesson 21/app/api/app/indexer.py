"""Пайплайн индексации урока 21."""

from __future__ import annotations

import os
from typing import Any

from . import storage
from .chunking import Chunk, build_chunks
from .corpus import corpus_stats, load_documents
from .embedding import DEFAULT_DIM, embed_many, embed_text


def _embedding_text(chunk: Chunk) -> str:
    return f"{chunk.title}\n{chunk.section}\n{chunk.text}"


def _build_strategy(
    strategy: str,
    chunks: list[Chunk],
    stats: dict[str, Any],
    corpus: dict[str, Any],
    dim: int,
) -> dict[str, Any]:
    vectors = embed_many((_embedding_text(chunk) for chunk in chunks), dim)
    return storage.save_index(strategy, chunks, vectors, stats, corpus)


def build_all(
    fixed_size: int | None = None,
    overlap: int | None = None,
    structure_max: int | None = None,
    dim: int = DEFAULT_DIM,
) -> dict[str, Any]:
    fixed_size = fixed_size or int(os.getenv("LESSON21_FIXED_SIZE", "800"))
    overlap = overlap if overlap is not None else int(os.getenv("LESSON21_FIXED_OVERLAP", "100"))
    structure_max = structure_max or int(os.getenv("LESSON21_STRUCTURE_MAX", "1200"))
    documents = load_documents()
    if not documents:
        raise RuntimeError("Корпус пуст: добавьте документы в Lesson 21/app/corpus")
    corpus = corpus_stats(documents)
    fixed, structure, comparison = build_chunks(
        documents, fixed_size, overlap, structure_max
    )
    fixed_payload = _build_strategy(
        "fixed", fixed, comparison["strategies"]["fixed"], corpus, dim
    )
    structure_payload = _build_strategy(
        "structure", structure, comparison["strategies"]["structure"], corpus, dim
    )
    return {
        "ok": True,
        "corpus": corpus,
        "comparison": comparison,
        "indexes": {
            "fixed": fixed_payload,
            "structure": structure_payload,
        },
        "config": {
            "fixed_size": fixed_size,
            "fixed_overlap": overlap,
            "structure_max": structure_max,
            "embedding_dim": dim,
        },
    }


def status() -> dict[str, Any]:
    documents = load_documents()
    return {
        "corpus": corpus_stats(documents),
        "storage": storage.index_status(),
    }


def comparison() -> dict[str, Any]:
    fixed = storage.read_summary("fixed")
    structure = storage.read_summary("structure")
    if not fixed or not structure:
        raise RuntimeError("Индексы ещё не собраны")
    fixed_stats = fixed["stats"]
    structure_stats = structure["stats"]
    return {
        "documents": fixed.get("corpus", {}).get("documents", 0),
        "chars": fixed.get("corpus", {}).get("chars", 0),
        "strategies": {
            "fixed": fixed_stats,
            "structure": structure_stats,
        },
        "delta": {
            "chunks": structure_stats["chunks"] - fixed_stats["chunks"],
            "contextless": structure_stats["contextless"] - fixed_stats["contextless"],
            "sentence_breaks": structure_stats["sentence_breaks"] - fixed_stats["sentence_breaks"],
            "function_breaks": structure_stats["function_breaks"] - fixed_stats["function_breaks"],
            "table_list_breaks": structure_stats["table_list_breaks"] - fixed_stats["table_list_breaks"],
        },
        "built_at": {
            "fixed": fixed.get("built_at"),
            "structure": structure.get("built_at"),
        },
    }


def search(query: str, strategy: str, top_k: int = 5) -> dict[str, Any]:
    if strategy not in storage.STRATEGIES:
        raise ValueError(f"Неизвестная стратегия: {strategy}")
    vector = embed_text(query)
    results = storage.search(strategy, vector, top_k)
    return {
        "query": query,
        "strategy": strategy,
        "top_k": top_k,
        "results": results,
    }
