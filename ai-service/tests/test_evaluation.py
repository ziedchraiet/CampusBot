import json

from app.evaluation import (
    EvalItem,
    evaluate_generation,
    evaluate_retrieval,
    first_relevant_rank,
    keywords_match,
    load_dataset,
    normalize,
    parse_judgement,
    percentile,
    relevant_chunk_ids,
    render_report,
    retrieval_metrics,
    summarize_generation,
)
from app.llm import NOT_FOUND_ANSWER
from app.retrieval import Candidate

CORPUS = [
    (1, "Article 5 – Une inscription tardive est possible jusqu'au 15 octobre."),
    (2, "Les frais de scolarité de la 3e année sont de 8 600 dinars."),
    (3, "La soutenance dure 45 minutes."),
]


def test_normalize_removes_accents_and_joins_thousands():
    assert normalize("  Frais :\n8 600 Dinars  Été ") == "frais : 8600 dinars ete"


def test_relevant_chunks_found_despite_line_breaks():
    assert relevant_chunk_ids(CORPUS, "inscription\ntardive est possible") == {1}


def test_retrieval_metrics():
    m = retrieval_metrics([1, 3, None, 6])
    assert m["recall@1"] == 0.25
    assert m["recall@3"] == 0.5
    assert m["recall@5"] == 0.5
    assert m["mrr@10"] == (1 + 1 / 3 + 1 / 6) / 4


def test_first_relevant_rank():
    assert first_relevant_rank([7, 2, 1], {1, 2}) == 2
    assert first_relevant_rank([7], {1}) is None


def test_keywords_with_alternatives():
    assert keywords_match("Elle coûte 8 600 dinars.", ["8600"])
    assert keywords_match("dans les 10 jours", ["dix jours|10 jours"])
    assert not keywords_match("dans les 10 jours", ["15 octobre", "10 jours"])


def test_percentile():
    assert percentile([], 95) == 0.0
    assert percentile(list(range(1, 101)), 95) == 95
    assert percentile([5.0], 50) == 5.0


def test_parse_judgement_is_clamped_and_tolerant():
    text = 'Voici : {"faithfulness": 1.4, "relevance": 0.5}'
    assert parse_judgement(text) == {"faithfulness": 1.0, "relevance": 0.5}
    assert parse_judgement("pas de JSON") == {"faithfulness": 0.0, "relevance": 0.0}


def test_load_dataset(tmp_path):
    path = tmp_path / "q.json"
    path.write_text(
        json.dumps({"items": [{"id": "Q1", "question": "?", "evidence": None, "keywords": []}]})
    )
    (item,) = load_dataset(path)
    assert not item.answerable


ITEMS = [
    EvalItem("Q1", "Date limite d'inscription ?", "inscription tardive", ["15 octobre"]),
    EvalItem("Q2", "Prix de la 3e année ?", "8 600 dinars", ["8600"]),
    EvalItem("H1", "Horaires de la bibliothèque ?", None),
]


def test_evaluate_retrieval_compares_strategies():
    strategies = {"parfait": lambda q: [1, 2] if "inscription" in q else [2], "vide": lambda q: []}
    results, ranks = evaluate_retrieval(ITEMS, CORPUS, strategies)
    assert results["parfait"]["recall@1"] == 1.0
    assert results["vide"]["recall@5"] == 0.0
    assert ranks["parfait"] == [1, 1]


def candidates(ids):
    return [Candidate(i, "Doc", "doc.pdf", 1, dict(CORPUS)[i]) for i in ids]


class ScriptedLLM:
    def __init__(self, answers):
        self.answers = answers

    def complete(self, messages, usage=None):
        question = messages[-1]["content"]
        for key, answer in self.answers.items():
            if key in question:
                return answer
        return NOT_FOUND_ANSWER


def test_generation_scores_accuracy_citations_and_refusals():
    llm = ScriptedLLM({"inscription": "Jusqu'au 15 octobre [1].", "Prix": "Je ne sais pas [1]."})
    judge = ScriptedLLM({"Réponse": '{"faithfulness": 1, "relevance": 0.8}'})
    retrieve = {
        "Date limite d'inscription ?": candidates([1]),
        "Prix de la 3e année ?": candidates([3]),
        "Horaires de la bibliothèque ?": [],
    }
    results = evaluate_generation(ITEMS, CORPUS, retrieve.get, llm, judge, log=lambda _: None)
    assert [r.correct for r in results] == [True, False, True]
    assert results[0].citation_ok is True
    assert results[0].faithfulness == 1.0

    summary = summarize_generation(results)
    assert summary["accuracy"] == 0.5
    assert summary["refusal_accuracy"] == 1.0
    assert summary["citation_accuracy"] == 1.0
    assert summary["errors"] == 0

    meta = {
        "date": "d",
        "documents": 1,
        "chunks": 3,
        "answerable": 2,
        "unanswerable": 1,
        "embedding_model": "e",
        "llm_model": "m",
        "generation_config": "hybride (RRF)",
    }
    report = render_report(
        meta,
        {"hybride": retrieval_metrics([1, None]) | {"latency_p50_ms": 5, "latency_p95_ms": 9}},
        summary,
        results,
    )
    assert "| hybride | 50 % |" in report
    assert "Q2" in report


def test_generation_records_errors_and_continues():
    class Broken:
        def complete(self, messages, usage=None):
            raise RuntimeError("quota")

    results = evaluate_generation(
        ITEMS[:1], CORPUS, lambda q: candidates([1]), Broken(), log=lambda _: None
    )
    assert results[0].error == "quota"
    assert summarize_generation(results)["errors"] == 1
