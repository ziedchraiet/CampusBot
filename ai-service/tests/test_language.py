"""Questions dans une autre langue que le corpus (US-09)."""

from app.evaluation import (
    EvalItem,
    GenerationResult,
    language_of,
    render_report,
    retrieval_by_language,
    retrieval_metrics,
    summarize_generation,
)
from app.llm import (
    NOT_FOUND_ANSWER,
    NOT_FOUND_ANSWER_EN,
    SYSTEM_PROMPT,
    is_refusal,
    looks_english,
    refusal_for,
)
from app.rag import RagService
from tests.conftest import FakeLLM, FakeRetriever


def test_language_detection():
    assert looks_english("Can I get a refund if I drop out on November 5th?")
    assert looks_english("How long does the PFE defense last?")
    assert not looks_english("Si j'abandonne le 5 novembre, est-ce que je suis remboursé ?")
    assert not looks_english("Combien coûte la 3e année ?")


def test_refusal_follows_question_language():
    assert refusal_for("What is the wifi password?") == NOT_FOUND_ANSWER_EN
    assert refusal_for("Quel est le mot de passe du wifi ?") == NOT_FOUND_ANSWER
    assert is_refusal(NOT_FOUND_ANSWER_EN + " [1]")
    assert is_refusal(NOT_FOUND_ANSWER)
    assert not is_refusal("No refund: the deadline was October 31 [1].")


def test_prompt_handles_cross_language_questions():
    assert NOT_FOUND_ANSWER_EN in SYSTEM_PROMPT
    assert "refund = remboursement" in SYSTEM_PROMPT


def test_english_refusal_from_llm_hides_sources(passages):
    rag = RagService(FakeRetriever(passages), FakeLLM(NOT_FOUND_ANSWER_EN))
    result = rag.ask("What is the wifi password?", 5)
    assert result.found is False
    assert result.sources == []


def test_no_passages_refuses_in_english():
    result = RagService(FakeRetriever([]), FakeLLM()).ask("What are the library hours?", 5)
    assert result.answer == NOT_FOUND_ANSWER_EN
    events = list(RagService(FakeRetriever([]), FakeLLM()).ask_stream("What is it?", 5))
    assert events[0] == ("token", {"text": NOT_FOUND_ANSWER_EN})


def test_metrics_split_by_language():
    assert language_of("E01") == "en" and language_of("EH01") == "en"
    assert language_of("Q01") == "fr" and language_of("H01") == "fr"

    items = [
        EvalItem("Q1", "Date ?", "15 octobre"),
        EvalItem("E1", "Date?", "15 octobre"),
        EvalItem("H1", "Wifi ?", None),
    ]
    by_lang = retrieval_by_language(items, {"hybride": [1, None]})
    assert by_lang["hybride"]["fr"]["recall@1"] == 1.0
    assert by_lang["hybride"]["en"]["recall@5"] == 0.0

    details = [
        GenerationResult("Q1", "Date ?", "15 octobre [1]", True, True, True, 10.0),
        GenerationResult("E1", "Date?", NOT_FOUND_ANSWER_EN, True, False, None, 10.0),
    ]
    meta = {
        "date": "d",
        "documents": 1,
        "chunks": 1,
        "answerable": 2,
        "unanswerable": 1,
        "embedding_model": "e",
        "llm_model": "m",
        "generation_config": "hybride",
    }
    latency = {"latency_p50_ms": 1, "latency_p95_ms": 1}
    retrieval = {"hybride": retrieval_metrics([1, None]) | latency}
    report = render_report(meta, retrieval, summarize_generation(details), details, by_lang)
    assert "| hybride | Anglais | 0 % | 0 % | 0.00 |" in report
    assert "| Français | 100 % |" in report
    assert "| Anglais | 0 % |" in report


def test_english_question_asks_for_english_answer(passages):
    from app.llm import build_messages

    english = build_messages("Can I get a refund?", passages)[-1]["content"]
    french = build_messages("Suis-je remboursé ?", passages)[-1]["content"]
    assert english.endswith("réponds en anglais.)")
    assert "anglais" not in french


class Translator:
    def __init__(self, answer="Puis-je être remboursé si j'abandonne le 5 novembre ?", fail=False):
        self.answer, self.fail, self.calls = answer, fail, 0

    def complete(self, messages, usage=None):
        self.calls += 1
        if self.fail:
            raise RuntimeError("quota")
        return self.answer


class RecordingRetriever(FakeRetriever):
    def __init__(self, passages):
        super().__init__(passages)
        self.queries = []

    def retrieve(self, question, top_k):
        self.queries.append(question)
        return super().retrieve(question, top_k)


def test_english_question_is_searched_in_french(passages):
    from app.rag import QueryTranslator

    translator = Translator()
    retriever, llm = RecordingRetriever(passages), FakeLLM()
    rag = RagService(retriever, llm, QueryTranslator(translator))
    rag.ask("Can I get a refund if I drop out on November 5th?", 5)
    list(rag.ask_stream("Can I get a refund if I drop out on November 5th?", 5))

    assert retriever.queries == ["Puis-je être remboursé si j'abandonne le 5 novembre ?"] * 2
    assert translator.calls == 1  # mise en cache
    prompt = llm.calls[0][-1]["content"]
    assert "Question : Puis-je être remboursé si j'abandonne le 5 novembre ?" in prompt
    assert "« Can I get a refund if I drop out on November 5th? ». Réponds en anglais." in prompt


def test_french_question_is_not_translated(passages):
    from app.rag import QueryTranslator

    translator = Translator()
    retriever = RecordingRetriever(passages)
    RagService(retriever, FakeLLM(), QueryTranslator(translator)).ask("Suis-je remboursé ?", 5)
    assert translator.calls == 0
    assert retriever.queries == ["Suis-je remboursé ?"]


def test_translation_failure_falls_back_to_original_question(passages):
    from app.rag import QueryTranslator

    retriever = RecordingRetriever(passages)
    rag = RagService(retriever, FakeLLM(), QueryTranslator(Translator(fail=True)))
    assert rag.ask("Can I get a refund?", 5).found is True
    assert retriever.queries == ["Can I get a refund?"]
