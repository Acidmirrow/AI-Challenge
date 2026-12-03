"""BM25-поиск по точным словам, идентификаторам и номерам версий."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9_.:/\-–—]*")


def tokenize(text: str) -> list[str]:
    """Нормализовать текст в токены, сохраняя версии и коды вроде 19.102-77."""
    tokens: list[str] = []
    for raw in TOKEN_RE.findall((text or "").lower()):
        token = raw.strip("._:/-–—")
        if token:
            tokens.append(token)
    return tokens


@dataclass(frozen=True)
class LexicalHit:
    index: int
    score: float
    matched_terms: tuple[str, ...]


class BM25Index:
    """Небольшой BM25-Okapi без внешней зависимости."""

    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.tokens = [tokenize(text) for text in texts]
        self.lengths = [len(tokens) for tokens in self.tokens]
        self.avg_len = sum(self.lengths) / max(1, len(self.lengths))
        self.term_freqs = [Counter(tokens) for tokens in self.tokens]
        document_freq: Counter[str] = Counter()
        for frequencies in self.term_freqs:
            document_freq.update(frequencies.keys())
        total = max(1, len(self.tokens))
        self.idf = {
            term: math.log(1.0 + (total - freq + 0.5) / (freq + 0.5))
            for term, freq in document_freq.items()
        }
        self._exact_texts = [text.lower() for text in texts]

    def search(self, query: str, top_n: int = 12) -> list[LexicalHit]:
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        unique = list(dict.fromkeys(query_tokens))
        scored: list[LexicalHit] = []
        for index, frequencies in enumerate(self.term_freqs):
            length = self.lengths[index] or 1
            score = 0.0
            matched: list[str] = []
            for term in unique:
                frequency = frequencies.get(term, 0)
                if not frequency:
                    continue
                matched.append(term)
                denominator = frequency + self.k1 * (
                    1.0 - self.b + self.b * length / max(1.0, self.avg_len)
                )
                score += self.idf.get(term, 0.0) * (
                    frequency * (self.k1 + 1.0)
                ) / max(1e-9, denominator)
            if not matched:
                continue
            # Идентификаторы, версии и коды ошибок должны получать бонус за
            # точное вхождение: для них лексический поиск и нужен.
            exact = " ".join(unique)
            if exact and exact in self._exact_texts[index]:
                score += 1.5
            scored.append(
                LexicalHit(
                    index=index,
                    score=score,
                    matched_terms=tuple(matched),
                )
            )
        scored.sort(key=lambda item: (-item.score, item.index))
        return scored[: max(1, min(int(top_n), len(scored)))]

    def status(self) -> dict[str, Any]:
        return {
            "documents": len(self.tokens),
            "vocabulary": len(self.idf),
            "avg_tokens": round(self.avg_len, 1),
        }
