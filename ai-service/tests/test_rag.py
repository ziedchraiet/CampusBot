from app.llm import NOT_FOUND_ANSWER, LLMNotConfiguredError, build_messages, normalize_citations
from app.rag import RagService, to_source
from tests.conftest import FakeLLM, FakeRetriever


def test_answer_contains_sources(passages):
    llm = FakeLLM()
    result = RagService(FakeRetriever(passages), llm).ask("Puis-je repasser un examen ?", 5)
    assert result.found is True
    assert [(s.filename, s.page) for s in result.sources] == [
        ("reglement.pdf", 12),
        ("calendrier.pdf", 2),
    ]
    # le LLM ne reçoit que les passages retrouvés
    prompt = llm.calls[0][1]["content"]
    assert "[1] (Règlement des études, page 12)" in prompt


def test_no_passages_means_not_found():
    result = RagService(FakeRetriever([]), FakeLLM()).ask("Question ?", 5)
    assert result.found is False
    assert result.answer == NOT_FOUND_ANSWER
    assert result.sources == []


def test_llm_refusal_hides_sources(passages):
    result = RagService(FakeRetriever(passages), FakeLLM(NOT_FOUND_ANSWER)).ask("Prix du café ?", 5)
    assert result.found is False
    assert result.sources == []


def test_missing_llm_key_still_returns_sources(passages):
    class NoKeyLLM:
        def complete(self, messages, usage=None):
            raise LLMNotConfiguredError

    result = RagService(FakeRetriever(passages), NoKeyLLM()).ask("Rattrapage ?", 5)
    assert result.found is True
    assert len(result.sources) == 2


def test_system_prompt_forbids_outside_knowledge(passages):
    system = build_messages("Q ?", passages)[0]["content"]
    assert "UNIQUEMENT" in system
    assert NOT_FOUND_ANSWER in system


def test_excerpt_is_truncated(passages):
    long = passages[0].__class__(9, "D", "d.pdf", 1, "mot " * 300, 0.1)
    assert len(to_source(long).excerpt) <= 401


def test_citations_are_normalized():
    assert (
        normalize_citations("Oui【2】, voir aussi [^1] et [3].") == "Oui[2], voir aussi [1] et [3]."
    )
    assert normalize_citations("Non【1†L1-L3】【2†source】.") == "Non[1][2]."
