"""Recherche hybride : sémantique (pgvector) + lexicale (BM25), fusion RRF, reranking optionnel."""

import re
import unicodedata
from dataclasses import dataclass, replace
from typing import Protocol

import numpy as np
from rank_bm25 import BM25Plus

FRENCH_STOPWORDS = frozenset(
    """a au aux avec ce ces dans de des du elle en et est eux il ils je la le les leur lui
    ma mais me mes moi mon ne nos notre nous on ou par pas pour qu que qui sa se ses son
    sur ta te tes toi ton tu un une vos votre vous y d l j m n s t c dit
    the of to and is""".split()
)


@dataclass(frozen=True)
class Candidate:
    chunk_id: int
    document: str
    filename: str
    page: int
    content: str
    score: float = 0.0


def tokenize(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return [t for t in re.findall(r"[a-z0-9]+", text) if t not in FRENCH_STOPWORDS]


class LexicalIndex:
    """Index BM25+ en mémoire (adapté à un corpus de quelques dizaines de PDF).

    BM25+ garde un IDF positif même sur un petit corpus ; seuls les passages qui
    contiennent au moins un mot de la question sont renvoyés.
    """

    def __init__(self, corpus: list[tuple[int, str]]) -> None:
        self.ids = [chunk_id for chunk_id, _ in corpus]
        self._tokens = [set(tokenize(text)) for _, text in corpus]
        self._bm25 = BM25Plus([tokenize(text) for _, text in corpus]) if corpus else None

    def search(self, query: str, limit: int) -> list[tuple[int, float]]:
        terms = tokenize(query)
        if self._bm25 is None or not terms:
            return []
        scores = self._bm25.get_scores(terms)
        matching = [i for i, toks in enumerate(self._tokens) if toks.intersection(terms)]
        matching.sort(key=lambda i: scores[i], reverse=True)
        return [(self.ids[i], float(scores[i])) for i in matching[:limit]]


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    """Fusionne plusieurs classements : score(d) = somme de 1 / (k + rang)."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


class SearchRepository(Protocol):
    def dense_search(self, embedding: np.ndarray, limit: int) -> list[Candidate]: ...
    def get_chunks(self, ids: list[int]) -> dict[int, Candidate]: ...


class Reranker(Protocol):
    def score(self, question: str, passages: list[str]) -> list[float]: ...


class HybridRetriever:
    def __init__(
        self,
        repository: SearchRepository,
        embedder,
        lexical: LexicalIndex,
        reranker: Reranker | None = None,
        candidates: int = 20,
    ) -> None:
        self.repository = repository
        self.embedder = embedder
        self.lexical = lexical
        self.reranker = reranker
        self.candidates = candidates

    def retrieve(self, question: str, top_k: int) -> list[Candidate]:
        query_vector = self.embedder.encode([question])[0]
        dense = self.repository.dense_search(query_vector, self.candidates)
        lexical = self.lexical.search(question, self.candidates)
        fused = reciprocal_rank_fusion([[c.chunk_id for c in dense], [i for i, _ in lexical]])
        fused = fused[: self.candidates]

        known = {c.chunk_id: c for c in dense}
        missing = [i for i, _ in fused if i not in known]
        known.update(self.repository.get_chunks(missing))
        results = [replace(known[i], score=s) for i, s in fused if i in known]

        if self.reranker and results:
            scores = self.reranker.score(question, [c.content for c in results])
            ranked = sorted(zip(results, scores, strict=True), key=lambda x: x[1], reverse=True)
            results = [replace(c, score=s) for c, s in ranked]
        return results[:top_k]
