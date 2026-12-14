from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, List

from .schemas import PolicyChunk

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "to",
    "was",
    "were",
    "with",
}


class SimpleTFIDFRetriever:
    def __init__(self, chunks: List[PolicyChunk]):
        self.chunks = list(chunks)
        self._doc_tokens = [self.tokenize(chunk.text) for chunk in self.chunks]
        self._doc_freq = self._build_doc_freq()
        self._idf = self._build_idf()
        self._doc_vectors = [self._vectorize(tokens) for tokens in self._doc_tokens]
        self._doc_norms = [self._norm(vector) for vector in self._doc_vectors]

    @staticmethod
    def tokenize(text: str) -> List[str]:
        raw_tokens = re.findall(r"[a-z0-9]+", text.lower())
        return [token for token in raw_tokens if token not in STOPWORDS]

    def retrieve(self, query: str, top_k: int = 3) -> List[PolicyChunk]:
        if not self.chunks:
            return []
        query_tokens = self.tokenize(query)
        query_vector = self._vectorize(query_tokens)
        query_norm = self._norm(query_vector)
        scored: List[tuple[float, int]] = []
        for index, doc_vector in enumerate(self._doc_vectors):
            if query_norm == 0.0 or self._doc_norms[index] == 0.0:
                score = 0.0
            else:
                dot = sum(
                    query_vector[token] * doc_vector.get(token, 0.0)
                    for token in query_vector
                )
                score = dot / (query_norm * self._doc_norms[index])
            scored.append((score, index))
        scored.sort(key = lambda item: (-item[0], item[1]))
        selected = scored[: max(1, top_k)]
        return [self.chunks[index] for _, index in selected]

    def _build_doc_freq(self) -> Counter:
        frequencies: Counter = Counter()
        for tokens in self._doc_tokens:
            for token in set(tokens):
                frequencies[token] += 1
        return frequencies

    def _build_idf(self) -> Dict[str, float]:
        total_docs = len(self.chunks)
        return {
            token: math.log((total_docs + 1) / (count + 1)) + 1.0
            for token, count in self._doc_freq.items()
        }

    def _vectorize(self, tokens: List[str]) -> Dict[str, float]:
        counts = Counter(tokens)
        return {
            token: count * self._idf.get(token, 1.0)
            for token, count in counts.items()
        }

    def _norm(self, vector: Dict[str, float]) -> float:
        return math.sqrt(sum(value * value for value in vector.values()))
