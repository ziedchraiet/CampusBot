#!/usr/bin/env python3
"""PoC autonome de la brique IA de CampusBot (Séance 3).

Pose des questions d'étudiants sur les vrais PDF de l'école, sans base de données ni serveur :
les documents sont lus et indexés en mémoire, puis chaque question suit le pipeline du service
(recherche hybride + reranking -> LLM Groq -> validation Pydantic -> mesure de latence).

Usage (depuis ai-service/) :
  python poc_inference.py                 # 3 questions réelles puis les cas limites
  python poc_inference.py --nominal       # uniquement les 3 questions réelles
  python poc_inference.py --edge          # uniquement les cas limites
  python poc_inference.py -q "Combien coûte la 3e année ?"
  python poc_inference.py --benchmark     # 10 questions, tableau pour docs/ai_benchmark.md

La clé du LLM est lue dans le fichier .env (LLM_API_KEY), jamais écrite dans le code.
"""

import argparse
import json
import logging
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
# Modèles déjà téléchargés : pas de vérification sur Internet (évite une attente pendant la démo)
_HUB = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
if (_HUB / "models--cross-encoder--mmarco-mMiniLMv2-L12-H384-v1").is_dir() and (
    _HUB / "models--sentence-transformers--paraphrase-multilingual-MiniLM-L12-v2"
).is_dir():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

from app.ai_service import AIAnalysisResult, AIErrorResult, AIService, load_documents  # noqa: E402
from app.config import Settings  # noqa: E402
from app.llm import LLMClient  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.ERROR)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA_DIRS = [ROOT / "data" / "raw", HERE / "evaluation" / "corpus"]

# Une question par cas d'usage : règle avec raisonnement, autre document, question en anglais
NOMINAL = [
    "Si j'abandonne le 5 novembre, est-ce que je suis remboursé ?",
    "Combien de temps dure le stage de fin d'études ?",
    "Can I enter the exam room if I arrive 40 minutes late?",
]

BENCHMARK = NOMINAL + [
    "Quel pourcentage d'absences entraîne l'interdiction de passer l'examen ?",
    "Un certificat médical signé par mon père qui est médecin est-il accepté ?",
    "Comment est composée la note d'un module en régime mixte ?",
    "Combien coûte la 3e année ?",
    "Quel taux de plagiat maximum est accepté pour le mémoire de PFE ?",
    "How long does the PFE defense last?",
    "Quel est le mot de passe du wifi de l'école ?",  # hors corpus : refus attendu
]

GREEN, RED, YELLOW, BOLD, DIM, RESET = (
    ("\033[32m", "\033[31m", "\033[33m", "\033[1m", "\033[2m", "\033[0m")
    if sys.stdout.isatty()
    else ("",) * 6
)


def title(text: str) -> None:
    print(f"\n{BOLD}{'=' * 78}\n  {text}\n{'=' * 78}{RESET}")


def step(text: str) -> None:
    print(f"\n{BOLD}--- {text} ---{RESET}")


def show(result: AIAnalysisResult | AIErrorResult, full_json: bool = True) -> None:
    if isinstance(result, AIErrorResult):
        print(f"{YELLOW}[ERREUR GÉRÉE]{RESET} code={result.code}  ({result.latency_ms:.0f} ms)")
        print(f"   {result.message}")
        print(f"{DIM}{result.model_dump_json(indent=2)}{RESET}")
        return
    color = {"answered": GREEN, "not_found": YELLOW, "degraded": YELLOW}[result.status]
    print(f"{color}[{result.status.upper()}]{RESET} validé par Pydantic (AIAnalysisResult)")
    print(f"   Réponse    : {result.answer}")
    for c in result.citations:
        print(
            f"   Source [{c.number}] : {c.document}, page {c.page} (pertinence {c.relevance:.2f})"
        )
    print(
        f"   {BOLD}Latence    : {result.latency_ms:.0f} ms{RESET}"
        f"  (recherche {result.retrieval_ms:.0f} ms + LLM {result.generation_ms:.0f} ms)"
        f"  · confiance {result.confidence:.2f}"
        f"  · {result.prompt_tokens}+{result.completion_tokens} jetons"
    )
    if full_json:
        print(f"{DIM}{result.model_dump_json(indent=2)}{RESET}")


def find_data_dir(arg: str | None) -> Path:
    if arg:
        return Path(arg)
    for directory in DATA_DIRS:
        if any(directory.glob("*.pdf")):
            return directory
    raise SystemExit("Aucun PDF trouvé dans data/raw ni evaluation/corpus.")


def load(settings: Settings, data_dir: Path) -> AIService:
    step("Chargement des documents et des modèles")
    start = time.perf_counter()
    service, indexed, skipped = AIService.from_settings(settings, data_dir)
    n_chunks = len(service.retriever.repository.chunks)
    print(f"   Dossier    : {data_dir.relative_to(ROOT)}")
    for name in indexed:
        print(f"   Indexé     : {name}")
    for skip in skipped:
        print(f"   Ignoré     : {skip.filename} ({skip.reason})")
    service.warmup()
    print(f"   {n_chunks} passages · modèle {service.model_version}")
    print(f"   Prêt en {time.perf_counter() - start:.1f} s (chargement fait une seule fois)")
    if not settings.llm_api_key:
        print(f"   {YELLOW}LLM_API_KEY absent du .env : réponses en mode dégradé{RESET}")
    return service


def run_nominal(service: AIService, questions: list[str]) -> None:
    for i, question in enumerate(questions, 1):
        step(f"[TEST {i}] {question}")
        show(service.safe_analyze(question))


def run_edge_cases(service: AIService, settings: Settings) -> None:
    title("CAS LIMITES (EDGE CASES)")

    step("[LIMITE 1] Question vide")
    show(service.safe_analyze("   "))

    step("[LIMITE 2] Question trop longue (5 000 caractères)")
    show(service.safe_analyze("Combien coûte la 3e année ? " * 180))

    step("[LIMITE 3] Question hors des documents (aucune invention attendue)")
    show(service.safe_analyze("Quel est le mot de passe du wifi de l'école ?"), full_json=False)

    step("[LIMITE 4] PDF corrompu et PDF vide dans le dossier")
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "corrompu.pdf").write_bytes(b"ceci n'est pas un PDF")
        (Path(tmp) / "vide.pdf").write_bytes(b"")
        _, indexed, skipped = load_documents(Path(tmp), settings.chunk_size, 150)
    print(f"{YELLOW}[ERREUR GÉRÉE]{RESET} {len(indexed)} fichier indexé, aucun plantage :")
    for skip in skipped:
        print(f"   Ignoré : {skip.filename} -> {skip.reason[:70]}")

    step("[LIMITE 5] LLM trop lent (timeout de 1 ms) : résultat par défaut")
    slow = LLMClient(
        settings.llm_base_url,
        settings.llm_api_key or "cle-de-demo",
        settings.llm_model,
        timeout=0.001,
        max_attempts=1,
    )
    degraded = AIService(service.retriever, slow, service.translator, service.reranked)
    show(degraded.safe_analyze("Combien de temps dure la soutenance du PFE ?"), full_json=False)


def run_benchmark(service: AIService, pause: float) -> None:
    title(f"BENCHMARK SUR {len(BENCHMARK)} QUESTIONS RÉELLES")
    print(f"   Pause de {pause:.0f} s entre deux questions (quota gratuit Groq : 8 000 jetons/min)")
    rows, latencies, valid = [], [], 0
    for i, question in enumerate(BENCHMARK, 1):
        if i > 1:
            time.sleep(pause)  # hors chronométrage
        result = service.safe_analyze(question)
        if isinstance(result, AIErrorResult):
            rows.append(f"| #{i:02d} | {question} | - | {result.latency_ms:.0f} | - | ERREUR | - |")
            continue
        valid += 1
        latencies.append(result.latency_ms)
        sources = ", ".join(f"{c.document} p.{c.page}" for c in result.citations) or "aucune"
        rows.append(
            f"| #{i:02d} | {question} | {len(question)} car. | {result.latency_ms:.0f} | "
            f"{result.confidence:.2f} | VALIDÉ ({result.status}) | {result.answer} — {sources} |"
        )
        print(f"#{i:02d} {result.status:<9} {result.latency_ms:>6.0f} ms  {question}")
    print("\n" + "\n".join(rows))
    if latencies:
        print(
            json.dumps(
                {
                    "latence_moyenne_ms": round(statistics.mean(latencies)),
                    "latence_mediane_ms": round(statistics.median(latencies)),
                    "latence_max_ms": round(max(latencies)),
                    "conformite_pydantic": f"{valid}/{len(BENCHMARK)}",
                },
                ensure_ascii=False,
                indent=2,
            )
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-q", "--question", help="poser une seule question")
    parser.add_argument("--nominal", action="store_true", help="questions réelles seulement")
    parser.add_argument("--edge", action="store_true", help="cas limites seulement")
    parser.add_argument("--benchmark", action="store_true", help="benchmark sur 10 questions")
    parser.add_argument("--pause", type=float, default=12, help="secondes entre 2 questions")
    parser.add_argument("--data", help="dossier de PDF (défaut : data/raw)")
    args = parser.parse_args()

    title("CAMPUSBOT — PoC DE LA BRIQUE IA (RAG) · SÉANCE 3")
    settings = Settings(_env_file=ROOT / ".env")  # type: ignore[call-arg]
    service = load(settings, find_data_dir(args.data))

    if args.question:
        step(args.question)
        show(service.safe_analyze(args.question))
    elif args.benchmark:
        run_benchmark(service, args.pause)
    else:
        if not args.edge:
            title("CAS NOMINAUX : QUESTIONS RÉELLES SUR LES DOCUMENTS DE L'ÉCOLE")
            run_nominal(service, NOMINAL)
        if not args.nominal:
            run_edge_cases(service, settings)
    title("FIN DU PoC — aucune exception non gérée")


if __name__ == "__main__":
    main()
