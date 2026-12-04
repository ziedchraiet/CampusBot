"""Orchestration : recherche des passages -> génération -> réponse avec sources."""

import logging
import time
from collections.abc import Iterator
from pathlib import Path

from app.ingestion import chunk_pages, file_checksum, read_pdf_pages, title_from_filename
from app.llm import (
    NOT_FOUND_ANSWER,
    CitationStream,
    LLMNotConfiguredError,
    LLMUnavailableError,
    build_messages,
)
from app.retrieval import Candidate
from app.schemas import AskResponse, IngestResponse, SkippedFile, Source, Trace

logger = logging.getLogger(__name__)

EXCERPT_LENGTH = 400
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


class RagService:
    def __init__(self, retriever, llm) -> None:
        self.retriever = retriever
        self.llm = llm

    def _response(self, answer: str, passages: list[Candidate], trace: Trace) -> AskResponse:
        found = bool(passages) and NOT_FOUND_ANSWER not in answer
        return AskResponse(
            answer=answer,
            found=found,
            sources=[to_source(p) for p in passages] if found else [],
            trace=trace,
        )

    def ask(self, question: str, top_k: int) -> AskResponse:
        start = time.perf_counter()
        passages = self.retriever.retrieve(question, top_k)
        trace = Trace(model=getattr(self.llm, "model", None), retrieval_ms=0, total_ms=0)
        trace.retrieval_ms = elapsed_ms(start)
        if not passages:
            trace.total_ms = elapsed_ms(start)
            return self._response(NOT_FOUND_ANSWER, [], trace)
        usage: dict = {}
        generation = time.perf_counter()
        try:
            answer = self.llm.complete(build_messages(question, passages), usage)
        except LLMNotConfiguredError:
            logger.warning("LLM non configuré : renvoi des passages seuls.")
            answer = NOT_CONFIGURED_ANSWER
        trace.generation_ms = elapsed_ms(generation)
        trace.total_ms = elapsed_ms(start)
        trace.prompt_tokens = usage.get("prompt_tokens", 0)
        trace.completion_tokens = usage.get("completion_tokens", 0)
        return self._response(answer, passages, trace)

    def ask_stream(self, question: str, top_k: int) -> Iterator[tuple[str, dict]]:
        """Événements (nom, données) : sources, puis token… , puis done (ou error)."""
        start = time.perf_counter()
        passages = self.retriever.retrieve(question, top_k)
        trace = Trace(model=getattr(self.llm, "model", None), retrieval_ms=0, total_ms=0)
        trace.retrieval_ms = elapsed_ms(start)
        if not passages:
            trace.total_ms = elapsed_ms(start)
            yield "token", {"text": NOT_FOUND_ANSWER}
            yield "done", self._response(NOT_FOUND_ANSWER, [], trace).model_dump()
            return

        yield "sources", {"sources": [to_source(p).model_dump() for p in passages]}
        usage: dict = {}
        parts: list[str] = []
        citations = CitationStream()
        generation = time.perf_counter()
        try:
            for piece in self.llm.stream(build_messages(question, passages), usage):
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
        yield "done", self._response("".join(parts).strip(), passages, trace).model_dump()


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
