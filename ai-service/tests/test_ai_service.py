"""Brique IA encapsulée (Séance 3) : AIService, schémas Pydantic et index en mémoire."""

import numpy as np
import pytest
from pydantic import ValidationError

from app.ai_service import (
    DEGRADED_ANSWER,
    AIAnalysisResult,
    AIErrorResult,
    AIService,
    InMemoryRepository,
    InvalidInputError,
    QuestionInput,
    load_documents,
)
from app.config import Settings
from app.llm import NOT_FOUND_ANSWER, LLMNotConfiguredError, LLMUnavailableError
from tests.conftest import FakeEmbedder, FakeLLM, FakeRetriever, make_pdf


class FailingLLM(FakeLLM):
    def __init__(self, error):
        super().__init__()
        self.error = error

    def complete(self, messages, usage=None):
        raise self.error


def test_answer_is_validated_with_cited_sources(passages):
    result = AIService(FakeRetriever(passages), FakeLLM("Oui, en juin [2].")).analyze(
        "Quand a lieu le rattrapage ?"
    )
    assert isinstance(result, AIAnalysisResult)
    assert result.status == "answered" and result.language == "fr"
    assert [c.number for c in result.citations] == [2]
    assert result.citations[0].document == "Calendrier"
    assert 0 < result.confidence <= 1
    assert result.latency_ms >= result.retrieval_ms
    assert result.prompt_tokens == 120 and result.model_version == "inconnu"


def test_answer_without_citation_keeps_the_best_passage(passages):
    result = AIService(FakeRetriever(passages), FakeLLM("Oui, en juin."), reranked=False).analyze(
        QuestionInput(question="Quand a lieu le rattrapage ?", top_k=2)
    )
    assert [c.number for c in result.citations] == [1]
    assert result.citations[0].relevance == pytest.approx(0.031)


def test_invented_citation_is_rejected(passages):
    service = AIService(FakeRetriever(passages), FakeLLM("Oui [1], voir aussi [9]."))
    with pytest.raises(ValidationError, match="sans passage"):
        service.analyze("Quand a lieu le rattrapage ?")
    error = service.safe_analyze("Quand a lieu le rattrapage ?")
    assert isinstance(error, AIErrorResult) and error.code == "INVALID_OUTPUT"


@pytest.mark.parametrize("question", ["   ", "ok", "x" * 1001])
def test_invalid_input_never_reaches_the_model(passages, question):
    llm = FakeLLM()
    service = AIService(FakeRetriever(passages), llm)
    with pytest.raises(InvalidInputError):
        service.analyze(question)
    error = service.safe_analyze(question)
    assert isinstance(error, AIErrorResult) and error.code == "INVALID_INPUT"
    assert llm.calls == []


def test_refusal_has_no_citation(passages):
    result = AIService(FakeRetriever(passages), FakeLLM(NOT_FOUND_ANSWER)).analyze(
        "Quel est le mot de passe du wifi ?"
    )
    assert result.status == "not_found"
    assert result.citations == [] and result.confidence == 0


@pytest.mark.parametrize(
    "error", [LLMUnavailableError("timeout"), LLMNotConfiguredError("pas de clé")]
)
def test_unavailable_llm_gives_degraded_result(passages, error):
    result = AIService(FakeRetriever(passages), FailingLLM(error)).analyze(
        "How long is the resit session?"
    )
    assert result.status == "degraded" and result.answer == DEGRADED_ANSWER
    assert result.language == "en"
    assert [c.number for c in result.citations] == [1, 2]


def test_unexpected_error_is_reported_not_raised(passages):
    service = AIService(FakeRetriever(passages), FailingLLM(KeyError("choices")))
    error = service.safe_analyze("Quand a lieu le rattrapage ?")
    assert isinstance(error, AIErrorResult) and error.code == "INTERNAL_ERROR"


def test_schema_rejects_inconsistent_results():
    base = {
        "question": "q",
        "answer": "Une réponse assez longue.",
        "language": "fr",
        "confidence": 0.5,
        "retrieval_ms": 1,
        "generation_ms": 1,
        "latency_ms": 2,
        "model_version": "m",
    }
    with pytest.raises(ValidationError, match="au moins un document"):
        AIAnalysisResult(status="answered", citations=[], **base)
    with pytest.raises(ValidationError, match="aucun document"):
        AIAnalysisResult(status="not_found", citations=[], **base)
    with pytest.raises(ValidationError):
        AIAnalysisResult(status="answered", citations=[], **base | {"confidence": 1.5})


def test_in_memory_repository_ranks_by_cosine(passages):
    vectors = np.asarray([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    repo = InMemoryRepository(passages, vectors)
    best = repo.dense_search(np.asarray([0.1, 0.9], dtype=np.float32), 1)
    assert [c.chunk_id for c in best] == [2] and best[0].score == pytest.approx(0.9)
    assert set(repo.get_chunks([1, 99])) == {1}
    assert len(repo.lexical_corpus()) == 2
    assert InMemoryRepository([], np.zeros((0, 2))).dense_search(vectors[0], 3) == []


def test_load_documents_skips_broken_files(tmp_path):
    (tmp_path / "guide.pdf").write_bytes(make_pdf(["Le stage dure 16 semaines."]))
    (tmp_path / "corrompu.pdf").write_bytes(b"pas un PDF")
    (tmp_path / "blanc.pdf").write_bytes(make_pdf([""]))
    chunks, indexed, skipped = load_documents(tmp_path, 800, 150)
    assert indexed == ["guide.pdf"]
    assert chunks[0].document == "Guide" and chunks[0].page == 1
    assert {s.filename for s in skipped} == {"corrompu.pdf", "blanc.pdf"}
    with pytest.raises(FileNotFoundError):
        load_documents(tmp_path / "absent", 800, 150)


def test_from_settings_builds_a_working_service(tmp_path, monkeypatch):
    monkeypatch.setattr("app.embeddings.SentenceTransformerEmbedder", lambda name: FakeEmbedder())
    (tmp_path / "guide.pdf").write_bytes(make_pdf(["Le stage dure 16 semaines."]))
    settings = Settings(_env_file=None, llm_api_key="", reranker_enabled=False)  # type: ignore[call-arg]
    service, indexed, skipped = AIService.from_settings(settings, tmp_path)
    assert indexed == ["guide.pdf"] and skipped == []
    assert service.translator is not None and not service.reranked
    service.warmup()
    result = service.analyze("Combien de temps dure le stage ?")
    assert result.status == "degraded"  # pas de clé : passages seuls, sans planter
    assert result.citations[0].document == "Guide"
