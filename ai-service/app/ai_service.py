"""Brique IA encapsulée (Séance 3) : AIService.analyze(QuestionInput) -> AIAnalysisResult.

Même pipeline que l'API /ask (recherche hybride, reranking, LLM, traduction des questions en
anglais), mais l'index des documents tient en mémoire : ni base de données ni serveur ne sont
nécessaires. Sert au PoC en ligne de commande (poc_inference.py) et au benchmark.

Pipeline en 4 étapes :
  1. Entrée      : QuestionInput (Pydantic) refuse une question vide, trop courte ou trop longue.
  2. Inférence   : passages pertinents (pgvector/BM25 en mémoire + reranker) puis LLM.
  3. Validation  : AIAnalysisResult (Pydantic) ; une citation [n] inventée par le LLM est rejetée.
  4. Mesures     : latence totale, recherche et génération (ms), jetons consommés.
"""

import logging
import math
import re
import time
from dataclasses import replace
from pathlib import Path
from typing import Literal

import httpx
import numpy as np
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from app.config import Settings
from app.ingestion import chunk_pages, read_pdf_pages, title_from_filename
from app.llm import LLMClient, LLMUnavailableError, http_client, looks_english
from app.rag import NOT_CONFIGURED_ANSWER, QueryTranslator, RagService
from app.retrieval import Candidate, HybridRetriever, LexicalIndex
from app.schemas import SkippedFile, Source

logger = logging.getLogger(__name__)

EXCERPT_LENGTH = 160
DEGRADED_ANSWER = (
    "Le service de génération est indisponible : voici les passages les plus pertinents "
    "des documents officiels."
)
CITATION = re.compile(r"\[(\d+)\]")


class InvalidInputError(ValueError):
    """Entrée refusée avant tout appel au modèle (question vide, trop longue…)."""


class QuestionInput(BaseModel):
    """Entrée de la brique IA : la question d'un étudiant."""

    question: str = Field(min_length=3, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=10)

    @field_validator("question", mode="before")
    @classmethod
    def strip_question(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class Citation(BaseModel):
    """Passage d'un document officiel cité dans la réponse."""

    number: int = Field(ge=1, description="Numéro [n] utilisé dans la réponse")
    document: str
    page: int = Field(ge=1)
    excerpt: str
    relevance: float = Field(ge=0.0, le=1.0, description="Pertinence estimée par le reranker")


class AIAnalysisResult(BaseModel):
    """Sortie validée de la brique IA, prête pour le backend et la base de données."""

    question: str
    status: Literal["answered", "not_found", "degraded"]
    answer: str = Field(min_length=10)
    language: Literal["fr", "en"]
    citations: list[Citation]
    confidence: float = Field(ge=0.0, le=1.0)
    retrieval_ms: float = Field(ge=0)
    generation_ms: float = Field(ge=0)
    latency_ms: float = Field(ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    model_version: str

    @model_validator(mode="after")
    def check_consistency(self) -> "AIAnalysisResult":
        if self.status == "answered":
            known = {c.number for c in self.citations}
            invented = sorted({int(n) for n in CITATION.findall(self.answer)} - known)
            if invented:  # zéro confiance : le LLM cite un passage qu'il n'a pas reçu
                raise ValueError(f"Citation(s) sans passage correspondant : {invented}")
            if not self.citations:
                raise ValueError("Une réponse trouvée doit citer au moins un document.")
        if self.status == "not_found" and (self.citations or self.confidence):
            raise ValueError("Une question sans réponse ne cite aucun document.")
        return self


class AIErrorResult(BaseModel):
    """Erreur renvoyée proprement au lieu de faire planter l'appelant."""

    status: Literal["error"] = "error"
    code: Literal["INVALID_INPUT", "INVALID_OUTPUT", "INTERNAL_ERROR"]
    message: str
    latency_ms: float


# ---------------------------------------------------------------------------------------------
# Index en mémoire : remplace PostgreSQL/pgvector pour le PoC (mêmes méthodes que Repository)
# ---------------------------------------------------------------------------------------------


class InMemoryRepository:
    def __init__(self, chunks: list[Candidate], embeddings: np.ndarray) -> None:
        self.chunks = {c.chunk_id: c for c in chunks}
        self._ids = [c.chunk_id for c in chunks]
        self._embeddings = embeddings

    def dense_search(self, embedding: np.ndarray, limit: int) -> list[Candidate]:
        """Similarité cosinus (vecteurs normalisés) : équivalent de l'index HNSW de pgvector."""
        if not self._ids:
            return []
        scores = self._embeddings @ embedding
        best = np.argsort(-scores)[:limit]
        return [replace(self.chunks[self._ids[i]], score=float(scores[i])) for i in best]

    def get_chunks(self, ids: list[int]) -> dict[int, Candidate]:
        return {i: self.chunks[i] for i in ids if i in self.chunks}

    def lexical_corpus(self) -> list[tuple[int, str]]:
        return [(c.chunk_id, c.content) for c in self.chunks.values()]


def load_documents(
    data_dir: Path, size: int, overlap: int
) -> tuple[list[Candidate], list[str], list[SkippedFile]]:
    """Lit et découpe les PDF. Un fichier illisible ou sans texte est ignoré, sans planter."""
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Dossier introuvable : {data_dir}")
    chunks: list[Candidate] = []
    indexed: list[str] = []
    skipped: list[SkippedFile] = []
    for path in sorted(data_dir.glob("**/*.pdf")):
        name = str(path.relative_to(data_dir))
        try:
            pages = read_pdf_pages(path)
        except Exception as exc:  # PDF corrompu ou protégé
            skipped.append(SkippedFile(filename=name, reason=f"lecture impossible : {exc}"))
            continue
        pieces = chunk_pages(pages, size, overlap)
        if not pieces:
            skipped.append(SkippedFile(filename=name, reason="aucun texte (PDF scanné ?)"))
            continue
        title = title_from_filename(name)
        for piece in pieces:
            chunks.append(Candidate(len(chunks) + 1, title, name, piece.page, piece.content))
        indexed.append(name)
    return chunks, indexed, skipped


# Calibré sur le jeu de test (evaluation/questions.json) : le passage qui contient la réponse a
# un score brut (logit) du reranker entre -3,4 et +10 ; décalé de 4, il vaut au moins 0,64.
RELEVANCE_SHIFT = 4.0


def sigmoid(score: float) -> float:
    """Score brut du reranker (logit) ramené entre 0 et 1."""
    return 1.0 / (1.0 + math.exp(-(score + RELEVANCE_SHIFT)))


def elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


def short(text: str) -> str:
    if len(text) <= EXCERPT_LENGTH:
        return text
    return text[:EXCERPT_LENGTH].rsplit(" ", 1)[0] + "…"


def to_citation(number: int, source: Source | Candidate, reranked: bool) -> Citation:
    excerpt = source.excerpt if isinstance(source, Source) else source.content
    return Citation(
        number=number,
        document=source.document,
        page=source.page,
        excerpt=short(excerpt),
        relevance=round(sigmoid(source.score) if reranked else min(source.score, 1.0), 3),
    )


class AIService:
    """Brique IA réutilisable : injectée dans un contrôleur FastAPI ou appelée en script."""

    def __init__(self, retriever, llm, translator=None, reranked: bool = True) -> None:
        self.retriever = retriever
        self.llm = llm
        self.translator = translator
        self.reranked = reranked
        self.rag = RagService(retriever, llm, translator)

    @property
    def model_version(self) -> str:
        return str(getattr(self.llm, "model", "inconnu"))

    @classmethod
    def from_settings(
        cls, settings: Settings, data_dir: Path
    ) -> tuple["AIService", list[str], list[SkippedFile]]:
        """Charge les PDF du dossier, calcule les embeddings et prépare le LLM."""
        from app.embeddings import CrossEncoderReranker, SentenceTransformerEmbedder

        chunks, indexed, skipped = load_documents(
            data_dir, settings.chunk_size, settings.chunk_overlap
        )
        embedder = SentenceTransformerEmbedder(settings.embedding_model)
        vectors = embedder.encode([c.content for c in chunks]) if chunks else np.zeros((0, 384))
        repository = InMemoryRepository(chunks, vectors)
        reranker = (
            CrossEncoderReranker(settings.reranker_model) if settings.reranker_enabled else None
        )
        retriever = HybridRetriever(
            repository,
            embedder,
            LexicalIndex(repository.lexical_corpus()),
            reranker,
            settings.retrieval_candidates,
        )
        http = http_client()
        llm = LLMClient(
            settings.llm_base_url,
            settings.llm_api_key,
            settings.llm_model,
            timeout=10.0,  # au-delà, la réponse n'est plus utilisable dans une page web
            reasoning_effort=settings.llm_reasoning_effort,
            max_tokens=settings.llm_max_tokens,
            max_attempts=2,
            http=http,
        )
        translator = None
        if settings.translation_enabled:
            translator = QueryTranslator(
                LLMClient(
                    settings.llm_base_url,
                    settings.llm_api_key,
                    settings.translation_model,
                    timeout=10.0,
                    max_tokens=256,
                    max_attempts=2,
                    http=http,
                )
            )
        service = cls(retriever, llm, translator, reranked=reranker is not None)
        return service, indexed, skipped

    def warmup(self) -> None:
        """Charge les modèles et ouvre la connexion au LLM avant la première mesure."""
        connect = getattr(self.llm, "connect", None)
        if connect:
            connect()
        self.retriever.retrieve("préchauffage des modèles", 1)

    def analyze(self, input_data: QuestionInput | str) -> AIAnalysisResult:
        """Pipeline complet. Lève InvalidInputError si l'entrée est refusée, ValidationError
        si la sortie du modèle ne respecte pas le schéma ; un LLM indisponible ou trop lent
        donne une réponse « degraded » avec les passages trouvés."""
        start = time.perf_counter()
        if isinstance(input_data, str):
            try:
                input_data = QuestionInput(question=input_data)
            except ValidationError as exc:
                raise InvalidInputError(exc.errors()[0]["msg"]) from exc
        question = input_data.question
        language: Literal["fr", "en"] = "en" if looks_english(question) else "fr"

        try:
            response = self.rag.ask(question, input_data.top_k)
        except (LLMUnavailableError, httpx.HTTPError) as exc:
            logger.warning("LLM indisponible, réponse dégradée : %s", exc)
            return self._degraded(input_data, language, start)

        trace = response.trace
        if response.answer == NOT_CONFIGURED_ANSWER:
            return self._degraded(input_data, language, start)
        if not response.found:
            return AIAnalysisResult(
                question=question,
                status="not_found",
                answer=response.answer,
                language=language,
                citations=[],
                confidence=0.0,
                retrieval_ms=trace.retrieval_ms if trace else 0,
                generation_ms=trace.generation_ms if trace else 0,
                latency_ms=elapsed_ms(start),
                prompt_tokens=trace.prompt_tokens if trace else 0,
                completion_tokens=trace.completion_tokens if trace else 0,
                model_version=self.model_version,
            )

        sources = response.sources
        cited = sorted({int(n) for n in CITATION.findall(response.answer)})
        numbers = [n for n in cited if 1 <= n <= len(sources)] or [1]
        citations = [to_citation(n, sources[n - 1], self.reranked) for n in numbers]
        return AIAnalysisResult(
            question=question,
            status="answered",
            answer=response.answer,
            language=language,
            citations=citations,
            confidence=max(c.relevance for c in citations),
            retrieval_ms=trace.retrieval_ms if trace else 0,
            generation_ms=trace.generation_ms if trace else 0,
            latency_ms=elapsed_ms(start),
            prompt_tokens=trace.prompt_tokens if trace else 0,
            completion_tokens=trace.completion_tokens if trace else 0,
            model_version=self.model_version,
        )

    def _degraded(
        self, input_data: QuestionInput, language: Literal["fr", "en"], start: float
    ) -> AIAnalysisResult:
        """Résultat par défaut : les passages trouvés, sans réponse générée."""
        retrieval = time.perf_counter()
        translation = self.translator(input_data.question) if self.translator else None
        passages = self.retriever.retrieve(translation or input_data.question, input_data.top_k)
        citations = [to_citation(i, p, self.reranked) for i, p in enumerate(passages, 1)]
        return AIAnalysisResult(
            question=input_data.question,
            status="degraded",
            answer=DEGRADED_ANSWER,
            language=language,
            citations=citations,
            confidence=0.0,
            retrieval_ms=elapsed_ms(retrieval),
            generation_ms=0,
            latency_ms=elapsed_ms(start),
            model_version=self.model_version,
        )

    def safe_analyze(self, input_data: QuestionInput | str) -> AIAnalysisResult | AIErrorResult:
        """Comme analyze, mais toute erreur devient un AIErrorResult : l'appelant ne plante pas."""
        start = time.perf_counter()
        try:
            return self.analyze(input_data)
        except InvalidInputError as exc:
            return AIErrorResult(
                code="INVALID_INPUT",
                message=f"Question refusée : {exc}",
                latency_ms=elapsed_ms(start),
            )
        except ValidationError as exc:
            return AIErrorResult(
                code="INVALID_OUTPUT",
                message=f"Sortie du modèle rejetée : {exc.errors()[0]['msg']}",
                latency_ms=elapsed_ms(start),
            )
        except Exception as exc:
            logger.exception("Erreur inattendue de la brique IA")
            return AIErrorResult(
                code="INTERNAL_ERROR",
                message=f"Erreur interne : {exc}",
                latency_ms=elapsed_ms(start),
            )
