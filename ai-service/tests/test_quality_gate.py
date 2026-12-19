"""Évaluation continue (CT) : seuils de qualité du RAG."""

import numpy as np

from app.ai_service import AIService, InMemoryRepository
from app.evaluation import EvalItem
from app.llm import NOT_FOUND_ANSWER
from app.quality_gate import GateResult, gate_generation, gate_retrieval, report, sample
from app.retrieval import Candidate
from tests.conftest import FakeLLM

PASSAGES = [
    Candidate(
        1, "Règlement", "r.pdf", 3, "Un retard de plus de 15 minutes est compté comme une absence."
    ),
    Candidate(2, "Règlement", "r.pdf", 6, "La soutenance est publique et dure 45 minutes."),
]
ITEMS = [
    EvalItem("Q01", "Combien de minutes de retard ?", "plus de 15 minutes", ["15 minutes"]),
    EvalItem("Q02", "Durée de la soutenance ?", "dure 45 minutes", ["45"]),
    EvalItem("E01", "How late?", "plus de 15 minutes", ["15"]),
    EvalItem("H01", "Horaires de la bibliothèque ?", None, []),
]


class ScriptedRetriever:
    """Renvoie le passage attendu en premier, sauf pour les questions listées dans `miss`."""

    def __init__(self, miss=()):
        self.repository = InMemoryRepository(PASSAGES, np.eye(2, dtype=np.float32))
        self.miss = set(miss)

    def retrieve(self, question, top_k):
        first = PASSAGES[1] if "soutenance" in question.lower() else PASSAGES[0]
        if question in self.miss:
            return []
        return [first, *[p for p in PASSAGES if p is not first]][:top_k]


class ScriptedLLM(FakeLLM):
    def complete(self, messages, usage=None):
        question = messages[-1]["content"].split("Question :")[-1]
        if "bibliothèque" in question:
            return NOT_FOUND_ANSWER
        return (
            "La soutenance dure 45 minutes [1]." if "soutenance" in question else "15 minutes [1]."
        )


def test_retrieval_gate_passes_and_ignores_english_and_unanswerable():
    result = GateResult()
    gate_retrieval(AIService(ScriptedRetriever(), FakeLLM(), reranked=False), ITEMS, result)
    assert result.metrics["retrieval.recall@5"] == 1.0
    assert result.metrics["retrieval.questions"] == 2
    assert result.failures == []


def test_retrieval_regression_fails_the_gate():
    result = GateResult()
    service = AIService(ScriptedRetriever(miss={"Durée de la soutenance ?"}), FakeLLM())
    gate_retrieval(service, ITEMS, result)
    assert result.metrics["retrieval.recall@5"] == 0.5
    assert any("recall@5" in f for f in result.failures)


def test_generation_gate_checks_answers_and_refusals():
    service = AIService(ScriptedRetriever(), ScriptedLLM(), reranked=False)
    result = GateResult()
    lines = gate_generation(service, [ITEMS[0], ITEMS[1], ITEMS[3]], result, pause=0)
    assert result.metrics["generation.exact"] == 1.0
    assert result.metrics["generation.refusal"] == 1.0
    assert result.failures == [] and len(lines) == 3


def test_wrong_answer_or_invented_answer_fails_the_gate():
    service = AIService(ScriptedRetriever(), FakeLLM("Je pense que c'est 10 minutes [1]."))
    result = GateResult()
    gate_generation(service, [ITEMS[0], ITEMS[3]], result, pause=0)
    assert result.metrics["generation.exact"] == 0
    assert result.metrics["generation.refusal"] == 0  # a répondu au lieu de refuser
    text = report(result, [])
    assert "❌ régression" in text and "generation.exact" in text


def test_slow_answers_fail_the_latency_gate():
    result = GateResult()
    result.check("generation.latency_p95_ms", 6000)
    assert result.failures


def test_sample_keeps_unanswerable_questions():
    items = [EvalItem(f"Q{i}", "q", "e") for i in range(20)] + [
        EvalItem(f"H{i}", "q", None) for i in range(5)
    ]
    chosen = sample(items, 8)
    assert len(chosen) == 8
    assert sum(i.evidence is None for i in chosen) == 2
