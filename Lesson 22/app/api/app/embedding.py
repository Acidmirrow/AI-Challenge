"""Локальный детерминированный эмбеддер без внешних API."""

from __future__ import annotations

import hashlib
import math
import os
import re
from typing import Iterable

TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9_]+")
DEFAULT_DIM = int(os.getenv("LESSON21_EMBEDDING_DIM", "384"))


def _bucket(token: str, dim: int) -> tuple[int, float]:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "big")
    return value % dim, 1.0 if value & 1 else -1.0


def embed_text(text: str, dim: int = DEFAULT_DIM) -> list[float]:
    """Хешированные word/char-эмбеддинги: воспроизводимо и полностью локально."""
    vector = [0.0] * dim
    tokens = [token.lower() for token in TOKEN_RE.findall(text)]
    for token in tokens:
        index, sign = _bucket(token, dim)
        vector[index] += sign * (1.0 + math.log1p(len(token)))
        for size in (3, 4):
            if len(token) >= size:
                for start in range(len(token) - size + 1):
                    gram = token[start : start + size]
                    gram_index, gram_sign = _bucket(f"g:{gram}", dim)
                    vector[gram_index] += gram_sign * 0.35
    for left, right in zip(tokens, tokens[1:]):
        index, sign = _bucket(f"{left} {right}", dim)
        vector[index] += sign * 0.6
    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        vector = [value / norm for value in vector]
    return vector


def embed_many(texts: Iterable[str], dim: int = DEFAULT_DIM) -> list[list[float]]:
    return [embed_text(text, dim) for text in texts]


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    return sum(a * b for a, b in zip(left, right))
