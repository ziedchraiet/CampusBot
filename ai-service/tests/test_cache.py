"""Cache Redis des réponses (Redis remplacé par un dictionnaire)."""

import pytest

from app.cache import AnswerCache, fingerprint, normalize_question
from app.llm import LLMNotConfiguredError, LLMUnavailableError
from app.rag import RagService
from tests.conftest import FakeLLM, FakeRetriever


class FakeRedis:
    def __init__(self):
        self.data, self.ttl = {}, {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key] = value.encode() if isinstance(value, str) else value
        self.ttl[key] = ex

    def incr(self, key):
        self.data[key] = str(int(self.data.get(key, b"0")) + 1).encode()


class DownRedis:
    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise ConnectionError("Redis injoignable")

        return fail


def make_rag(passages, llm=None, redis=None):
    cache = AnswerCache(redis if redis is not None else FakeRedis(), 3600, "v1")
    return RagService(FakeRetriever(passages), llm or FakeLLM(), cache=cache), cache


def test_question_normalization():
    assert normalize_question("  Combien coûte la 3e  année ? ") == "combien coûte la 3e année"
    assert normalize_question("Combien coûte la 3e année") == "combien coûte la 3e année"


def test_second_identical_question_skips_the_llm(passages):
    llm = FakeLLM()
    rag, cache = make_rag(passages, llm)
    first = rag.ask("Puis-je repasser un examen ?", 5)
    second = rag.ask("puis-je repasser un examen", 5)

    assert len(llm.calls) == 1
    assert second.answer == first.answer and second.sources == first.sources
    assert second.trace.cached is True and second.trace.prompt_tokens == 0
    assert first.trace.cached is False
    assert set(cache.client.ttl.values()) == {3600}


def test_cached_answer_is_streamed(passages):
    llm = FakeLLM()
    rag, _ = make_rag(passages, llm)
    list(rag.ask_stream("Rattrapage ?", 5))
    events = list(rag.ask_stream("Rattrapage ?", 5))

    assert len(llm.calls) == 1
    assert [name for name, _ in events] == ["sources", "token", "done"]
    assert events[1][1]["text"] == llm.answer
    assert events[2][1]["trace"]["cached"] is True


def test_documents_change_invalidates_answers(passages):
    llm = FakeLLM()
    rag, cache = make_rag(passages, llm)
    rag.ask("Rattrapage ?", 5)
    cache.invalidate()
    rag.ask("Rattrapage ?", 5)
    assert len(llm.calls) == 2


def test_cache_key_depends_on_model_and_prompt():
    assert fingerprint("modele-a", "consignes") != fingerprint("modele-b", "consignes")
    assert fingerprint("m", "consignes v1") != fingerprint("m", "consignes v2")


def test_fallback_and_errors_are_not_cached(passages):
    class NoKey:
        def complete(self, messages, usage=None):
            raise LLMNotConfiguredError

    rag, cache = make_rag(passages, NoKey())
    rag.ask("Rattrapage ?", 5)
    assert not [k for k in cache.client.data if ":answer:" in k]

    class Saturated:
        def complete(self, messages, usage=None):
            raise LLMUnavailableError("quota")

    rag, cache = make_rag(passages, Saturated())
    with pytest.raises(LLMUnavailableError):
        rag.ask("Rattrapage ?", 5)
    assert cache.client.data == {}


def test_refusals_are_not_cached(passages):
    from app.llm import NOT_FOUND_ANSWER

    llm = FakeLLM(NOT_FOUND_ANSWER)
    rag, cache = make_rag(passages, llm)
    rag.ask("Mot de passe du wifi ?", 5)
    rag.ask("Mot de passe du wifi ?", 5)
    assert len(llm.calls) == 2
    assert not [k for k in cache.client.data if ":answer:" in k]


def test_redis_down_still_answers(passages):
    llm = FakeLLM()
    rag, cache = make_rag(passages, llm, DownRedis())
    assert rag.ask("Rattrapage ?", 5).found is True
    assert list(rag.ask_stream("Rattrapage ?", 5))[-1][0] == "done"
    cache.invalidate()  # ne lève pas d'erreur
    assert len(llm.calls) == 2
