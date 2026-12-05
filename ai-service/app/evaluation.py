"""Évaluation hors ligne du RAG sur un jeu de questions de référence (« golden dataset »).

Usage (dans le conteneur) :
    python -m app.evaluation --dataset evaluation/questions.json --out /data/eval
    python -m app.evaluation ... --generate --judge   # + génération et LLM juge (consomme du quota)

Mesures :
- Recherche : Recall@1/3/5 et MRR@10 pour 4 configurations
  (dense, BM25, hybride, hybride + reranker).
- Génération : exactitude (mots-clés attendus), refus hors corpus, citation correcte,
  latence P50/P95.
- Juge LLM (méthode inspirée de Ragas) : faithfulness et answer relevance, notées de 0 à 1.
"""

import argparse
import json
import math
import re
import statistics
import time
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from app.llm import NOT_FOUND_ANSWER, build_messages, is_refusal
from app.retrieval import Candidate

KS = (1, 3, 5)
DEPTH = 10


# --------------------------------------------------------------------------- jeu de test


@dataclass(frozen=True)
class EvalItem:
    id: str
    question: str
    evidence: str | None
    keywords: list[str] = field(default_factory=list)

    @property
    def answerable(self) -> bool:
        return self.evidence is not None

    @property
    def language(self) -> str:
        return language_of(self.id)


LANGUAGES = {"fr": "Français", "en": "Anglais"}


def language_of(item_id: str) -> str:
    """Les identifiants E… (et EH… hors corpus) désignent les questions en anglais."""
    return "en" if item_id.startswith("E") else "fr"


def load_dataset(path: Path) -> list[EvalItem]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [EvalItem(**item) for item in data["items"]]


def normalize(text: str) -> str:
    """Minuscules, sans accents ni espaces superflus ; « 8 600 » devient « 8600 »."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("’", "'").replace("‑", "-")
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"(?<=\d) (?=\d)", "", text)


def relevant_chunk_ids(corpus: list[tuple[int, str]], evidence: str | None) -> set[int]:
    """Passages qui contiennent la phrase de référence (aucun pour une question hors corpus)."""
    if evidence is None:
        return set()
    needle = normalize(evidence)
    return {chunk_id for chunk_id, content in corpus if needle in normalize(content)}


# --------------------------------------------------------------------------- métriques


def first_relevant_rank(ranked_ids: list[int], relevant: set[int]) -> int | None:
    for rank, chunk_id in enumerate(ranked_ids, start=1):
        if chunk_id in relevant:
            return rank
    return None


def retrieval_metrics(ranks: list[int | None]) -> dict[str, float]:
    n = len(ranks) or 1
    metrics = {f"recall@{k}": sum(1 for r in ranks if r and r <= k) / n for k in KS}
    metrics["mrr@10"] = sum(1 / r for r in ranks if r and r <= DEPTH) / n
    return metrics


def keywords_match(answer: str, keywords: list[str]) -> bool:
    """Chaque mot-clé doit apparaître ; « a|b » accepte l'une ou l'autre forme."""
    text = normalize(answer)
    return all(any(normalize(alt) in text for alt in kw.split("|")) for kw in keywords)


def cited_numbers(answer: str) -> set[int]:
    return {int(n) for n in re.findall(r"\[(\d+)\]", answer)}


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(
        len(ordered) - 1, max(0, math.ceil(p / 100 * len(ordered)) - 1)
    )  # rang le plus proche
    return ordered[index]


def parse_judgement(text: str) -> dict[str, float]:
    """Extrait {"faithfulness": x, "relevance": y} de la réponse du juge, bornés entre 0 et 1."""
    match = re.search(r"\{.*\}", text, re.S)
    data = json.loads(match.group(0)) if match else {}
    return {
        key: min(1.0, max(0.0, float(data.get(key, 0.0)))) for key in ("faithfulness", "relevance")
    }


JUDGE_PROMPT = """Tu évalues la réponse d'un assistant RAG. Donne deux notes entre 0 et 1 :
- faithfulness : part des affirmations de la réponse qui sont appuyées par les extraits
  (1 = tout est appuyé, 0 = rien ne l'est). Une réponse qui dit ne pas savoir vaut 1.
- relevance : la réponse répond-elle directement et complètement à la question ?
Réponds uniquement en JSON : {"faithfulness": <nombre>, "relevance": <nombre>}"""


def judge_messages(question: str, passages: list[Candidate], answer: str) -> list[dict[str, str]]:
    context = "\n\n".join(f"[{i}] {p.content}" for i, p in enumerate(passages, start=1))
    return [
        {"role": "system", "content": JUDGE_PROMPT},
        {
            "role": "user",
            "content": f"Extraits :\n{context}\n\nQuestion : {question}\n\nRéponse : {answer}",
        },
    ]


# --------------------------------------------------------------------------- exécution


@dataclass
class GenerationResult:
    id: str
    question: str
    answer: str
    answerable: bool
    correct: bool
    citation_ok: bool | None
    latency_ms: float
    faithfulness: float | None = None
    relevance: float | None = None
    error: str | None = None


def evaluate_retrieval(
    items: list[EvalItem],
    corpus: list[tuple[int, str]],
    strategies: dict[str, Callable[[str], list[int]]],
) -> tuple[dict[str, dict[str, float]], dict[str, list[int | None]]]:
    answerable = [it for it in items if it.answerable]
    relevant = {it.id: relevant_chunk_ids(corpus, it.evidence) for it in answerable}
    missing = [it.id for it in answerable if not relevant[it.id]]
    if missing:
        raise ValueError(f"Phrase de référence introuvable dans le corpus : {missing}")

    results, all_ranks = {}, {}
    for name, search in strategies.items():
        ranks, latencies = [], []
        for it in answerable:
            start = time.perf_counter()
            ranked = search(it.question)
            latencies.append((time.perf_counter() - start) * 1000)
            ranks.append(first_relevant_rank(ranked, relevant[it.id]))
        metrics = retrieval_metrics(ranks)
        metrics["latency_p50_ms"] = percentile(latencies, 50)
        metrics["latency_p95_ms"] = percentile(latencies, 95)
        results[name], all_ranks[name] = metrics, ranks
    return results, all_ranks


def evaluate_generation(
    items: list[EvalItem],
    corpus: list[tuple[int, str]],
    retrieve: Callable[[str], list[Candidate]],
    llm,
    judge=None,
    pause: float = 0.0,
    log: Callable[[str], None] = print,
    translate: Callable[[str], str | None] | None = None,
) -> list[GenerationResult]:
    results = []
    for it in items:
        relevant = relevant_chunk_ids(corpus, it.evidence)
        start = time.perf_counter()
        try:
            passages = retrieve(it.question)
            translation = translate(it.question) if translate else None
            messages = build_messages(it.question, passages, translation)
            answer = llm.complete(messages) if passages else ""
            answer = answer or NOT_FOUND_ANSWER
        except Exception as exc:  # quota épuisé, réseau… : noté, l'évaluation continue
            results.append(
                GenerationResult(
                    it.id, it.question, "", it.answerable, False, None, 0.0, error=str(exc)
                )
            )
            log(f"{it.id} erreur : {exc}")
            continue
        latency = (time.perf_counter() - start) * 1000
        refused = is_refusal(answer)
        if it.answerable:
            correct = not refused and keywords_match(answer, it.keywords)
            cited = [passages[n - 1] for n in cited_numbers(answer) if 0 < n <= len(passages)]
            citation_ok = any(p.chunk_id in relevant for p in cited)
        else:
            correct, citation_ok = refused, None
        result = GenerationResult(
            it.id, it.question, answer, it.answerable, correct, citation_ok, latency
        )
        if judge is not None and not refused:
            try:
                scores = parse_judgement(
                    judge.complete(judge_messages(it.question, passages, answer))
                )
                result.faithfulness, result.relevance = scores["faithfulness"], scores["relevance"]
            except Exception as exc:
                log(f"{it.id} juge indisponible : {exc}")
        results.append(result)
        log(f"{it.id} {'OK ' if correct else 'KO '} {latency:6.0f} ms  {answer[:80]!r}")
        time.sleep(pause)
    return results


def summarize_generation(results: list[GenerationResult]) -> dict[str, Any]:
    done = [r for r in results if r.error is None]
    answerable = [r for r in done if r.answerable]
    refusal = [r for r in done if not r.answerable]
    faith = [r.faithfulness for r in done if r.faithfulness is not None]
    relevance = [r.relevance for r in done if r.relevance is not None]
    latencies = [r.latency_ms for r in done]

    def ratio(values):
        return sum(values) / len(values) if values else 0.0

    return {
        "questions": len(results),
        "errors": len(results) - len(done),
        "accuracy": ratio([r.correct for r in answerable]),
        "refusal_accuracy": ratio([r.correct for r in refusal]),
        "citation_accuracy": ratio([bool(r.citation_ok) for r in answerable if r.correct]),
        "faithfulness": statistics.mean(faith) if faith else None,
        "relevance": statistics.mean(relevance) if relevance else None,
        "latency_p50_ms": percentile(latencies, 50),
        "latency_p95_ms": percentile(latencies, 95),
    }


# --------------------------------------------------------------------------- rapport


def pct(x: float) -> str:
    return f"{x * 100:.0f} %"


def retrieval_by_language(
    items: list[EvalItem], ranks: dict[str, list[int | None]]
) -> dict[str, dict[str, dict[str, float]]]:
    """Recall/MRR par langue, à partir des rangs renvoyés par evaluate_retrieval."""
    languages = [it.language for it in items if it.answerable]
    return {
        name: {
            lang: retrieval_metrics(
                [r for r, lg in zip(values, languages, strict=True) if lg == lang]
            )
            for lang in LANGUAGES
            if lang in languages
        }
        for name, values in ranks.items()
    }


def render_report(
    meta: dict,
    retrieval: dict[str, dict[str, float]],
    generation: dict | None,
    details: list[GenerationResult],
    by_language: dict[str, dict[str, dict[str, float]]] | None = None,
) -> str:
    lines = [
        "# Évaluation du RAG",
        "",
        f"- Date : {meta['date']}",
        f"- Corpus : {meta['documents']} document(s), {meta['chunks']} passages",
        f"- Jeu de test : {meta['answerable']} questions avec réponse, "
        f"{meta['unanswerable']} questions hors corpus",
        f"- Modèle d'embeddings : `{meta['embedding_model']}`",
        f"- Traduction des questions en anglais : {meta.get('translation') or 'non'}",
        "",
        "## Recherche des passages",
        "",
        "Un passage est pertinent s'il contient la phrase de référence de la question.",
        "",
        "| Configuration | Recall@1 | Recall@3 | Recall@5 | MRR@10 | Latence P50 | Latence P95 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, m in retrieval.items():
        lines.append(
            f"| {name} | {pct(m['recall@1'])} | {pct(m['recall@3'])} | {pct(m['recall@5'])} "
            f"| {m['mrr@10']:.2f} | {m['latency_p50_ms']:.0f} ms | {m['latency_p95_ms']:.0f} ms |"
        )
    if by_language and any(len(langs) > 1 for langs in by_language.values()):
        lines += [
            "",
            "### Par langue de la question (corpus en français)",
            "",
            "| Configuration | Langue | Recall@1 | Recall@5 | MRR@10 |",
            "| :--- | :--- | ---: | ---: | ---: |",
        ]
        for name, langs in by_language.items():
            for lang, m in langs.items():
                lines.append(
                    f"| {name} | {LANGUAGES[lang]} | {pct(m['recall@1'])} "
                    f"| {pct(m['recall@5'])} | {m['mrr@10']:.2f} |"
                )
    if generation:
        g = generation
        lines += [
            "",
            f"## Réponses générées ({meta['generation_config']}, modèle `{meta['llm_model']}`)",
            "",
            "| Métrique | Résultat |",
            "| :--- | ---: |",
            f"| Réponses exactes (questions avec réponse) | {pct(g['accuracy'])} |",
            f"| Refus corrects (questions hors corpus) | {pct(g['refusal_accuracy'])} |",
            f"| Citation pointant vers le bon passage | {pct(g['citation_accuracy'])} |",
        ]
        if g["faithfulness"] is not None:
            lines.append(f"| Faithfulness (LLM juge) | {g['faithfulness']:.2f} |")
            lines.append(f"| Answer relevance (LLM juge) | {g['relevance']:.2f} |")
        lines += [
            f"| Latence totale P50 | {g['latency_p50_ms'] / 1000:.1f} s |",
            f"| Latence totale P95 | {g['latency_p95_ms'] / 1000:.1f} s |",
            f"| Erreurs (quota, réseau) | {g['errors']} / {g['questions']} |",
        ]
        languages = sorted({language_of(r.id) for r in details}, key=list(LANGUAGES).index)
        if len(languages) > 1:
            lines += [
                "",
                "| Langue | Réponses exactes | Refus corrects | Faithfulness |",
                "| :--- | ---: | ---: | ---: |",
            ]
            for lang in languages:
                sub = summarize_generation([r for r in details if language_of(r.id) == lang])
                faith = f"{sub['faithfulness']:.2f}" if sub["faithfulness"] is not None else "–"
                lines.append(
                    f"| {LANGUAGES[lang]} | {pct(sub['accuracy'])} "
                    f"| {pct(sub['refusal_accuracy'])} | {faith} |"
                )
        wrong = [r for r in details if not r.correct]
        if wrong:
            lines += [
                "",
                "### Réponses à revoir",
                "",
                "| Id | Question | Réponse |",
                "| :--- | :--- | :--- |",
            ]
            for r in wrong:
                answer = (r.error or r.answer).replace("\n", " ").replace("|", "/")[:220]
                lines.append(f"| {r.id} | {r.question} | {answer} |")
    return "\n".join(lines) + "\n"


def main() -> None:  # pragma: no cover - exécuté dans le conteneur
    from datetime import datetime

    from app.config import get_settings
    from app.embeddings import CrossEncoderReranker
    from app.llm import LLMClient
    from app.main import Services
    from app.retrieval import HybridRetriever

    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--dataset", default="evaluation/questions.json")
    parser.add_argument("--out", default="/data/eval")
    parser.add_argument("--reranker-model", default=None)
    parser.add_argument("--no-reranker", action="store_true")
    parser.add_argument("--rerank-candidates", type=int, default=None, help="passages reclassés")
    parser.add_argument("--generate", action="store_true", help="évalue aussi les réponses du LLM")
    parser.add_argument("--judge", action="store_true", help="note faithfulness/relevance par LLM")
    parser.add_argument("--judge-model", default="openai/gpt-oss-20b")
    parser.add_argument(
        "--config", default="hybride", help="configuration utilisée pour --generate"
    )
    parser.add_argument("--pause", type=float, default=8.0, help="pause entre questions (quota)")
    parser.add_argument("--lang", choices=["fr", "en"], help="ne garder qu'une langue")
    parser.add_argument(
        "--no-translation", action="store_true", help="questions anglaises cherchées telles quelles"
    )
    args = parser.parse_args()

    settings = get_settings()
    services = Services(settings)
    items = load_dataset(Path(args.dataset))
    if args.lang:
        items = [it for it in items if it.language == args.lang]
    corpus = services.repository.lexical_corpus()
    repo, embedder, lexical = services.repository, services.embedder, services.retriever.lexical
    candidates = settings.retrieval_candidates

    def bm25(question: str) -> list[Candidate]:
        ids = [i for i, _ in lexical.search(question, DEPTH)]
        chunks = repo.get_chunks(ids)
        return [chunks[i] for i in ids if i in chunks]

    hybrid = HybridRetriever(repo, embedder, lexical, None, candidates)
    retrievers: dict[str, Callable[[str], list[Candidate]]] = {
        "dense (pgvector)": lambda q: repo.dense_search(embedder.encode([q])[0], DEPTH),
        "BM25": lambda q: bm25(q),
        "hybride (RRF)": lambda q: hybrid.retrieve(q, DEPTH),
    }
    if not args.no_reranker:
        model = args.reranker_model or settings.reranker_model
        reranked = HybridRetriever(
            repo,
            embedder,
            lexical,
            CrossEncoderReranker(model),
            args.rerank_candidates or candidates,
        )
        retrievers[f"hybride + reranker ({model.split('/')[-1]})"] = lambda q: reranked.retrieve(
            q, DEPTH
        )

    translate = None if args.no_translation else services.rag.translator

    def translated(search):
        return lambda q: search((translate(q) if translate else None) or q)

    retrievers = {name: translated(search) for name, search in retrievers.items()}

    def ranked_ids(search):
        return lambda q: [c.chunk_id for c in search(q)]

    embedder.encode(["préchauffage"])
    for search in retrievers.values():  # charge les modèles avant de mesurer la latence
        search("préchauffage")
    retrieval, ranks = evaluate_retrieval(
        items, corpus, {name: ranked_ids(s) for name, s in retrievers.items()}
    )

    generation, details, config = None, [], None
    if args.generate:
        config = next(n for n in retrievers if n.startswith(args.config))
        search = retrievers[config]
        llm = services.rag.llm
        judge = (
            LLMClient(settings.llm_base_url, settings.llm_api_key, args.judge_model, max_tokens=512)
            if args.judge
            else None
        )
        details = evaluate_generation(
            items,
            corpus,
            lambda q: search(q)[: settings.top_k],
            llm,
            judge,
            args.pause,
            translate=translate,
        )
        generation = summarize_generation(details)

    documents = services.repository.list_documents()
    meta = {
        "date": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "documents": len(documents),
        "chunks": len(corpus),
        "answerable": sum(it.answerable for it in items),
        "unanswerable": sum(not it.answerable for it in items),
        "embedding_model": settings.embedding_model,
        "llm_model": settings.llm_model,
        "generation_config": config,
        "translation": None if translate is None else settings.translation_model,
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "rapport.md").write_text(
        render_report(meta, retrieval, generation, details, retrieval_by_language(items, ranks)),
        "utf-8",
    )
    (out / "resultats.json").write_text(
        json.dumps(
            {
                "meta": meta,
                "retrieval": retrieval,
                "retrieval_by_language": retrieval_by_language(items, ranks),
                "generation": generation,
                "details": [asdict(r) for r in details],
            },
            ensure_ascii=False,
            indent=1,
        ),
        "utf-8",
    )
    print((out / "rapport.md").read_text("utf-8"))
    services.close()


if __name__ == "__main__":
    main()
