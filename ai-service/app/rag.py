"""Orchestration : recherche des passages -> génération -> réponse avec sources."""

import logging
import time
from collections.abc import Iterator
from pathlib import Path

from app.ingestion import chunk_pages, file_checksum, read_pdf_pages, title_from_filename
from app.llm import (
    CitationStream,
    LLMNotConfiguredError,
    LLMUnavailableError,
    build_messages,
    is_refusal,
    looks_english,
    refusal_for,
    translation_messages,
)
from app.retrieval import Candidate
from app.schemas import AskResponse, IngestResponse, SkippedFile, Source, Trace

logger = logging.getLogger(__name__)

EXCERPT_LENGTH = 400
CACHE_SIZE = 1000
NOT_CONFIGURED_ANSWER = (
    "Le modèle de langage n'est pas configuré (LLM_API_KEY manquant). "
    "Voici les passages les plus pertinents trouvés dans les documents officiels."
)


def elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


def to_source(candidate: Candidate) -> Source:
    excerpt = candidate.content
    if len(excerpt) > EXCERPT_LENGTH:
        excerpt = excerpt[:EXCERPT_LENGTH].rsplit(" ", 1)[0] + "…"
    return Source(
        chunk_id=candidate.chunk_id,
        document=candidate.document,
        filename=candidate.filename,
        page=candidate.page,
        excerpt=excerpt,
        score=round(candidate.score, 4),
    )


class QueryTranslator:
    """Traduit en français les questions posées en anglais (le corpus est en français).

    La recherche lexicale (BM25) ne peut pas relier « refund » à « remboursement » : on cherche
    avec la traduction, et le LLM reçoit la question d'origine et sa traduction.
    """

    def __init__(self, llm) -> None:
        self.llm = llm
        self._cache: dict[str, str | None] = {}

    def __call__(self, question: str) -> str | None:
        if not looks_english(question):
            return None
        if question not in self._cache:
            if len(self._cache) >= CACHE_SIZE:
                self._cache.clear()
            try:
                translation = self.llm.complete(translation_messages(question)).strip()
            except Exception:  # traduction indisponible : on cherche avec la question d'origine
                logger.warning("Traduction de la question impossible", exc_info=True)
                translation = ""
            self._cache[question] = translation or None
        return self._cache[question]


class RagService:
    def __init__(self, retriever, llm, translator=None, cache=None) -> None:
        self.retriever = retriever
        self.llm = llm
        self.translator = translator
        self.cache = cache

    def _cached(self, question: str, top_k: int, start: float) -> AskResponse | None:
        hit = self.cache.get(question, top_k) if self.cache else None
        if hit is not None:
            elapsed = elapsed_ms(start)
            hit.trace = Trace(
                model=getattr(self.llm, "model", None),
                retrieval_ms=0,
                ttft_ms=elapsed,
                total_ms=elapsed,
                cached=True,
            )
        return hit

    def _remember(self, question: str, top_k: int, response: AskResponse) -> None:
        """Seules les vraies réponses sont mises en cache : ni les dépannages, ni les refus
        (un refus à tort resterait servi 24 h ; un refus coûte peu de toute façon)."""
        if self.cache and response.found and response.answer != NOT_CONFIGURED_ANSWER:
            self.cache.set(question, top_k, response)

    def _retrieve(self, question: str, top_k: int) -> tuple[list[Candidate], str | None]:
        translation = self.translator(question) if self.translator else None
        return self.retriever.retrieve(translation or question, top_k), translation

    def _response(self, answer: str, passages: list[Candidate], trace: Trace) -> AskResponse:
        found = bool(passages) and not is_refusal(answer)
        return AskResponse(
            answer=answer,
            found=found,
            sources=[to_source(p) for p in passages] if found else [],
            trace=trace,
        )

    def ask(self, question: str, top_k: int) -> AskResponse:
        start = time.perf_counter()
        if hit := self._cached(question, top_k, start):
            return hit
        passages, translation = self._retrieve(question, top_k)
        trace = Trace(model=getattr(self.llm, "model", None), retrieval_ms=0, total_ms=0)
        trace.retrieval_ms = elapsed_ms(start)
        if not passages:
            trace.total_ms = elapsed_ms(start)
            return self._response(refusal_for(question), [], trace)
        usage: dict = {}
        generation = time.perf_counter()
        try:
            answer = self.llm.complete(build_messages(question, passages, translation), usage)
        except LLMNotConfiguredError:
            logger.warning("LLM non configuré : renvoi des passages seuls.")
            answer = NOT_CONFIGURED_ANSWER
        trace.generation_ms = elapsed_ms(generation)
        trace.total_ms = elapsed_ms(start)
        trace.prompt_tokens = usage.get("prompt_tokens", 0)
        trace.completion_tokens = usage.get("completion_tokens", 0)
        response = self._response(answer, passages, trace)
        self._remember(question, top_k, response)
        return response

    def ask_stream(self, question: str, top_k: int) -> Iterator[tuple[str, dict]]:
        """Événements (nom, données) : sources, puis token… , puis done (ou error)."""
        start = time.perf_counter()
        if hit := self._cached(question, top_k, start):
            if hit.sources:
                yield "sources", {"sources": [s.model_dump() for s in hit.sources]}
            yield "token", {"text": hit.answer}
            yield "done", hit.model_dump()
            return
        passages, translation = self._retrieve(question, top_k)
        trace = Trace(model=getattr(self.llm, "model", None), retrieval_ms=0, total_ms=0)
        trace.retrieval_ms = elapsed_ms(start)
        if not passages:
            trace.total_ms = elapsed_ms(start)
            refusal = refusal_for(question)
            yield "token", {"text": refusal}
            yield "done", self._response(refusal, [], trace).model_dump()
            return

        yield "sources", {"sources": [to_source(p).model_dump() for p in passages]}
        usage: dict = {}
        parts: list[str] = []
        citations = CitationStream()
        generation = time.perf_counter()
        try:
            for piece in self.llm.stream(build_messages(question, passages, translation), usage):
                if trace.ttft_ms is None:
                    trace.ttft_ms = elapsed_ms(start)
                text = citations.feed(piece)
                if text:
                    parts.append(text)
                    yield "token", {"text": text}
            if tail := citations.flush():
                parts.append(tail)
                yield "token", {"text": tail}
        except LLMNotConfiguredError:
            parts = [NOT_CONFIGURED_ANSWER]
            yield "token", {"text": NOT_CONFIGURED_ANSWER}
        except LLMUnavailableError as exc:
            logger.warning("Génération interrompue : %s", exc)
            yield (
                "error",
                {
                    "detail": "Le service de génération est momentanément saturé. "
                    "Réessayez dans une minute."
                },
            )
            return
        trace.generation_ms = elapsed_ms(generation)
        trace.total_ms = elapsed_ms(start)
        trace.prompt_tokens = usage.get("prompt_tokens", 0)
        trace.completion_tokens = usage.get("completion_tokens", 0)
        response = self._response("".join(parts).strip(), passages, trace)
        self._remember(question, top_k, response)
        yield "done", response.model_dump()


def ingest_file(
    repository, embedder, path: Path, name: str, chunk_size: int, chunk_overlap: int
) -> int | SkippedFile:
    """Indexe un PDF. Renvoie le nombre de passages, ou la raison pour laquelle il est ignoré."""
    checksum = file_checksum(path)
    if repository.get_checksum(name) == checksum:
        return SkippedFile(filename=name, reason="déjà indexé (inchangé)")
    try:
        pages = read_pdf_pages(path)
    except Exception as exc:  # PDF corrompu ou protégé
        return SkippedFile(filename=name, reason=f"lecture impossible : {exc}")
    chunks = chunk_pages(pages, chunk_size, chunk_overlap)
    if not chunks:
        return SkippedFile(filename=name, reason="aucun texte (PDF scanné ?)")
    embeddings = embedder.encode([c.content for c in chunks])
    repository.replace_document(
        name, title_from_filename(name), len(pages), checksum, chunks, embeddings
    )
    logger.info("Indexé %s : %d pages, %d passages", name, len(pages), len(chunks))
    return len(chunks)


def ingest_directory(
    repository, embedder, data_dir: Path, chunk_size: int, chunk_overlap: int
) -> IngestResponse:
    """Indexe tous les PDF du dossier. Les fichiers inchangés (même checksum) sont ignorés."""
    indexed: list[str] = []
    skipped: list[SkippedFile] = []
    total_chunks = 0
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Dossier introuvable : {data_dir}")

    for path in sorted(data_dir.glob("**/*.pdf")):
        name = str(path.relative_to(data_dir))
        result = ingest_file(repository, embedder, path, name, chunk_size, chunk_overlap)
        if isinstance(result, SkippedFile):
            skipped.append(result)
        else:
            indexed.append(name)
            total_chunks += result

    return IngestResponse(indexed=indexed, skipped=skipped, chunks=total_chunks)
