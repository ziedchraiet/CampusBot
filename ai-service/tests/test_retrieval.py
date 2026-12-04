from app.retrieval import (
    Candidate,
    HybridRetriever,
    LexicalIndex,
    reciprocal_rank_fusion,
    tokenize,
)


def test_tokenize_removes_accents_and_stopwords():
    assert tokenize("Le règlement de l'École") == ["reglement", "ecole"]


def test_rrf_favours_documents_ranked_by_both():
    fused = reciprocal_rank_fusion([[1, 2, 3], [3, 1, 4]])
    ids = [doc_id for doc_id, _ in fused]
    assert ids[0] == 1  # bien classé dans les deux listes
    assert set(ids) == {1, 2, 3, 4}


def test_bm25_finds_exact_reference():
    index = LexicalIndex(
        [
            (1, "Les absences sont justifiées par un certificat médical."),
            (2, "Article 27 : la session de rattrapage concerne les modules non validés."),
            (3, "Le calendrier universitaire est publié en septembre."),
        ]
    )
    results = index.search("que dit l'article 27 ?", limit=3)
    assert results[0][0] == 2


def test_lexical_index_empty_corpus():
    assert LexicalIndex([]).search("rattrapage", 5) == []


class FakeRepository:
    def __init__(self, dense, extra):
        self.dense = dense
        self.extra = extra

    def dense_search(self, embedding, limit):
        return self.dense[:limit]

    def get_chunks(self, ids):
        return {i: self.extra[i] for i in ids if i in self.extra}


def test_hybrid_retriever_merges_dense_and_lexical(fake_embedder):
    a = Candidate(1, "Doc A", "a.pdf", 1, "Les inscriptions ouvrent en septembre.")
    b = Candidate(2, "Doc B", "b.pdf", 4, "Article 27 : rattrapage des modules.")
    lexical = LexicalIndex([(1, a.content), (2, b.content)])
    retriever = HybridRetriever(FakeRepository(dense=[a], extra={2: b}), fake_embedder, lexical)

    results = retriever.retrieve("article 27 rattrapage", top_k=5)

    assert {r.chunk_id for r in results} == {1, 2}
    assert all(r.score > 0 for r in results)


class FakeReranker:
    def score(self, question, passages):
        return [1.0 if "rattrapage" in p else 0.0 for p in passages]


def test_reranker_reorders_results(fake_embedder):
    a = Candidate(1, "Doc A", "a.pdf", 1, "Inscriptions en septembre.")
    b = Candidate(2, "Doc B", "b.pdf", 2, "Session de rattrapage en juin.")
    retriever = HybridRetriever(
        FakeRepository([a, b], {}), fake_embedder, LexicalIndex([]), FakeReranker()
    )
    assert retriever.retrieve("question", top_k=1)[0].chunk_id == 2
