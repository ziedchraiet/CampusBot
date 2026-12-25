"""Évaluation continue (CT) : le pipeline RAG garde-t-il sa qualité ?

Exécuté par la CI à chaque modification du service IA et chaque semaine. Sans base de données :
le document de test est indexé en mémoire (AIService), puis le jeu de questions de référence
(evaluation/questions.json) est rejoué. Le script échoue (code 1) si une métrique passe sous
son seuil : un changement de prompt, de modèle ou de découpage qui dégrade les réponses est bloqué.

  python -m app.quality_gate                    # recherche seule (sans LLM, sans quota)
  python -m app.quality_gate --generate 12      # + 12 réponses générées (clé LLM requise)
"""

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.ai_service import AIErrorResult, AIService
from app.config import Settings
from app.evaluation import (
    EvalItem,
    first_relevant_rank,
    keywords_match,
    language_of,
    load_dataset,
    relevant_chunk_ids,
    retrieval_metrics,
)

HERE = Path(__file__).resolve().parent.parent

# Seuils : mesures actuelles (docs/evaluation.md) moins une petite marge
THRESHOLDS = {
    "retrieval.recall@5": 0.95,
    "retrieval.mrr@10": 0.80,
    "generation.exact": 0.85,
    "generation.refusal": 1.0,
    "generation.latency_p95_ms": 5000,
}


@dataclass
class GateResult:
    metrics: dict[str, float] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)

    def check(self, name: str, value: float) -> None:
        self.metrics[name] = value
        limit = THRESHOLDS[name]
        too_slow = name.endswith("_ms") and value > limit
        too_low = not name.endswith("_ms") and value < limit
        if too_slow or too_low:
            self.failures.append(f"{name} = {value:.3g} (seuil {limit})")


def gate_retrieval(service: AIService, items: list[EvalItem], result: GateResult) -> None:
    """Recall@k et MRR sur les questions en français qui ont une réponse (sans LLM)."""
    corpus = service.retriever.repository.lexical_corpus()
    ranks = []
    for item in items:
        if item.evidence is None or language_of(item.id) != "fr":
            continue
        ranked = service.retriever.retrieve(item.question, 10)
        relevant = relevant_chunk_ids(corpus, item.evidence)
        ranks.append(first_relevant_rank([c.chunk_id for c in ranked], relevant))
    metrics = retrieval_metrics(ranks)
    result.check("retrieval.recall@5", metrics["recall@5"])
    result.check("retrieval.mrr@10", metrics["mrr@10"])
    result.metrics["retrieval.questions"] = len(ranks)


def sample(items: list[EvalItem], limit: int) -> list[EvalItem]:
    """Questions avec réponse et hors corpus, en proportion (au moins 2 hors corpus)."""
    answerable = [i for i in items if i.evidence is not None]
    unanswerable = [i for i in items if i.evidence is None]
    n_out = min(len(unanswerable), max(2, limit // 4))
    step = max(1, len(answerable) // max(1, limit - n_out))
    return answerable[::step][: limit - n_out] + unanswerable[:n_out]


def gate_generation(
    service: AIService, items: list[EvalItem], result: GateResult, pause: float
) -> list[str]:
    """Réponses exactes (mots-clés attendus) et refus des questions hors corpus."""
    exact, refused, answerable, unanswerable, latencies, lines = 0, 0, 0, 0, [], []
    for n, item in enumerate(items):
        if n:
            time.sleep(pause)  # quota gratuit du LLM
        output = service.safe_analyze(item.question)
        if isinstance(output, AIErrorResult) or output.status == "degraded":
            ok = False
            detail = output.message if isinstance(output, AIErrorResult) else "LLM indisponible"
        else:
            latencies.append(output.latency_ms)
            detail = output.answer[:90]
            if item.evidence is None:
                ok = output.status == "not_found"
            else:
                ok = output.status == "answered" and keywords_match(output.answer, item.keywords)
        if item.evidence is None:
            unanswerable += 1
            refused += ok
        else:
            answerable += 1
            exact += ok
        lines.append(f"| {item.id} | {'✅' if ok else '❌'} | {detail} |")
    result.check("generation.exact", exact / answerable if answerable else 1.0)
    result.check("generation.refusal", refused / unanswerable if unanswerable else 1.0)
    if latencies:
        latencies.sort()
        p95 = latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))]
        result.check("generation.latency_p95_ms", p95)
    return lines


def report(result: GateResult, lines: list[str]) -> str:
    out = [
        "## Évaluation continue du RAG (CT)",
        "",
        "| Métrique | Valeur | Seuil |",
        "|---|---|---|",
    ]
    for name, value in result.metrics.items():
        limit = THRESHOLDS.get(name, "")
        shown = f"{value:.0f}" if name.endswith(("_ms", "questions")) else f"{value:.2%}"
        out.append(f"| {name} | {shown} | {limit} |")
    out.append("")
    out.append(
        "**Résultat : " + ("✅ qualité maintenue**" if not result.failures else "❌ régression**")
    )
    out += [f"- {f}" for f in result.failures]
    if lines:
        out += ["", "| Question | OK | Réponse |", "|---|---|---|", *lines]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - exécuté par la CI
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", default=str(HERE / "evaluation" / "questions.json"))
    parser.add_argument("--corpus", default=str(HERE / "evaluation" / "corpus"))
    parser.add_argument("--generate", type=int, default=0, help="nombre de réponses générées")
    parser.add_argument("--pause", type=float, default=12.0)
    parser.add_argument("--json", help="écrire les métriques dans ce fichier")
    args = parser.parse_args(argv)

    settings = Settings(_env_file=HERE.parent / ".env")  # type: ignore[call-arg]
    service, _, _ = AIService.from_settings(settings, Path(args.corpus))
    items = load_dataset(Path(args.dataset))
    result = GateResult()
    gate_retrieval(service, items, result)
    lines: list[str] = []
    if args.generate:
        if not settings.llm_api_key:
            print("LLM_API_KEY absent : évaluation des réponses ignorée.")
        else:
            french = [i for i in items if language_of(i.id) == "fr"]
            lines = gate_generation(service, sample(french, args.generate), result, args.pause)

    text = report(result, lines)
    print(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    if args.json:
        Path(args.json).write_text(json.dumps(result.metrics, indent=2), encoding="utf-8")
    return 1 if result.failures else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
