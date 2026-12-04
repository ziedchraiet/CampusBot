"""Orchestration : recherche des passages -> génération -> réponse avec sources."""

import logging
from pathlib import Path

from app.ingestion import chunk_pages, file_checksum, read_pdf_pages, title_from_filename
from app.llm import NOT_FOUND_ANSWER, LLMNotConfiguredError, build_messages
from app.retrieval import Candidate
from app.schemas import AskResponse, IngestResponse, SkippedFile, Source

logger = logging.getLogger(__name__)

EXCERPT_LENGTH = 400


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

    def ask(self, question: str, top_k: int) -> AskResponse:
        passages = self.retriever.retrieve(question, top_k)
        if not passages:
            return AskResponse(answer=NOT_FOUND_ANSWER, found=False, sources=[])
        try:
            answer = self.llm.complete(build_messages(question, passages))
        except LLMNotConfiguredError:
            logger.warning("LLM non configuré : renvoi des passages seuls.")
            answer = (
                "Le modèle de langage n'est pas configuré (LLM_API_KEY manquant). "
                "Voici les passages les plus pertinents trouvés dans les documents officiels."
            )
        found = NOT_FOUND_ANSWER not in answer
        return AskResponse(
            answer=answer,
            found=found,
            sources=[to_source(p) for p in passages] if found else [],
        )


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
