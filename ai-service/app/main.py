"""Micro-service IA de CampusBot (FastAPI). Documentation interactive : /docs"""

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from pgvector.psycopg import register_vector
from psycopg_pool import ConnectionPool

from app.cache import AnswerCache, fingerprint
from app.config import Settings, get_settings
from app.documents import (
    MAX_UPLOAD_BYTES,
    DocumentRejectedError,
    check_pdf,
    resolve_inside,
    safe_pdf_name,
)
from app.embeddings import CrossEncoderReranker, SentenceTransformerEmbedder
from app.ingestion import file_checksum
from app.llm import SYSTEM_PROMPT, LLMClient, LLMUnavailableError, http_client
from app.rag import QueryTranslator, RagService, ingest_directory, ingest_file
from app.repository import Repository
from app.retrieval import HybridRetriever, LexicalIndex
from app.schemas import (
    AskRequest,
    AskResponse,
    DocumentOut,
    IngestResponse,
    SkippedFile,
    UploadResponse,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class Services:
    """Regroupe les dépendances, pour pouvoir les remplacer par des doublures dans les tests."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.pool = ConnectionPool(settings.database_url, configure=register_vector, open=True)
        self.repository = Repository(self.pool)
        self.embedder = SentenceTransformerEmbedder(settings.embedding_model)
        reranker = (
            CrossEncoderReranker(settings.reranker_model) if settings.reranker_enabled else None
        )
        self.retriever = HybridRetriever(
            self.repository,
            self.embedder,
            LexicalIndex(self.repository.lexical_corpus()),
            reranker,
            settings.retrieval_candidates,
        )
        http = http_client()
        llm = LLMClient(
            settings.llm_base_url,
            settings.llm_api_key,
            settings.llm_model,
            settings.llm_timeout_seconds,
            reasoning_effort=settings.llm_reasoning_effort,
            max_tokens=settings.llm_max_tokens,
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
        self.cache = None
        if settings.redis_url:
            import redis

            self.cache = AnswerCache(
                redis.Redis.from_url(settings.redis_url, socket_timeout=0.5),
                settings.cache_ttl_seconds,
                fingerprint(settings.llm_model, SYSTEM_PROMPT, settings.reranker_model),
            )
        self.rag = RagService(self.retriever, llm, translator, self.cache)

    def documents_changed(self) -> None:
        """Nouvel index lexical et réponses en cache périmées."""
        self.refresh_lexical_index()
        if self.cache:
            self.cache.invalidate()

    def warmup(self) -> None:
        """Charge les modèles au démarrage : la première question n'attend pas leur chargement."""
        self.rag.llm.connect()
        try:
            self.retriever.retrieve("préchauffage des modèles", 1)
        except Exception:  # base vide ou modèle indisponible : chargement à la première question
            logging.getLogger(__name__).warning("Préchauffage impossible", exc_info=True)

    def refresh_lexical_index(self) -> None:
        self.retriever.lexical = LexicalIndex(self.repository.lexical_corpus())

    def ingest(self) -> IngestResponse:
        s = self.settings
        result = ingest_directory(
            self.repository, self.embedder, Path(s.data_dir), s.chunk_size, s.chunk_overlap
        )
        if result.indexed:
            self.documents_changed()
        return result

    @property
    def data_dir(self) -> Path:
        return Path(self.settings.data_dir)

    def add_document(self, filename: str, content: bytes) -> UploadResponse:
        """Enregistre le PDF dans le dossier de données puis l'indexe immédiatement."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        path = self.data_dir / filename
        previous = path.read_bytes() if path.exists() else None
        path.write_bytes(content)
        if self.repository.get_checksum(filename) == file_checksum(path):
            return UploadResponse(filename=filename, status="unchanged", chunks=0)

        s = self.settings
        result = ingest_file(
            self.repository, self.embedder, path, filename, s.chunk_size, s.chunk_overlap
        )
        if isinstance(result, SkippedFile):
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(previous)
            raise DocumentRejectedError(f"Document refusé : {result.reason}")
        self.documents_changed()
        return UploadResponse(filename=filename, status="indexed", chunks=result)

    def delete_document(self, document_id: int) -> bool:
        filename = self.repository.delete_document(document_id)
        if filename is None:
            return False
        path = resolve_inside(self.data_dir, filename)
        if path:
            path.unlink(missing_ok=True)
        self.documents_changed()
        return True

    def document_path(self, document_id: int) -> Path | None:
        filename = self.repository.get_filename(document_id)
        return resolve_inside(self.data_dir, filename) if filename else None

    def close(self) -> None:
        self.pool.close()


def create_app(init_services: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if init_services:
            app.state.services = Services(get_settings())
            await run_in_threadpool(app.state.services.warmup)
        yield
        if init_services:
            app.state.services.close()

    app = FastAPI(
        title="CampusBot – Service IA",
        description="Recherche hybride (pgvector + BM25) et génération de réponses avec sources.",
        version="0.1.0",
        lifespan=lifespan,
    )

    def get_services(request: Request) -> Services:
        return request.app.state.services

    @app.get("/health")
    def health(services: Services = Depends(get_services)) -> dict[str, str]:
        try:
            services.repository.ping()
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Base de données indisponible") from exc
        return {"status": "ok"}

    @app.post("/ask", response_model=AskResponse)
    def ask(payload: AskRequest, services: Services = Depends(get_services)) -> AskResponse:
        try:
            return services.rag.ask(payload.question, payload.top_k)
        except LLMUnavailableError as exc:
            raise HTTPException(
                status_code=503,
                detail="Le service de génération est momentanément saturé. "
                "Réessayez dans une minute.",
            ) from exc

    @app.post("/ask/stream")
    def ask_stream(payload: AskRequest, services: Services = Depends(get_services)):
        """Réponse en streaming (Server-Sent Events) : sources, token…, done ou error."""

        def events():
            try:
                for name, data in services.rag.ask_stream(payload.question, payload.top_k):
                    yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            except Exception:
                logging.getLogger(__name__).exception("Erreur pendant le streaming")
                detail = json.dumps({"detail": "Erreur interne du service IA."})
                yield f"event: error\ndata: {detail}\n\n"

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/ingest", response_model=IngestResponse)
    def ingest(services: Services = Depends(get_services)) -> IngestResponse:
        try:
            return services.ingest()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/documents", response_model=list[DocumentOut])
    def documents(services: Services = Depends(get_services)) -> list[DocumentOut]:
        return services.repository.list_documents()

    @app.post("/documents", response_model=UploadResponse, status_code=201)
    async def upload_document(
        file: UploadFile, services: Services = Depends(get_services)
    ) -> UploadResponse:
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Fichier trop volumineux (20 Mo maximum).")
        try:
            check_pdf(file.filename, content)
            name = safe_pdf_name(file.filename)
            return await run_in_threadpool(services.add_document, name, content)
        except DocumentRejectedError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.delete("/documents/{document_id}", status_code=204)
    def delete_document(document_id: int, services: Services = Depends(get_services)) -> Response:
        if not services.delete_document(document_id):
            raise HTTPException(status_code=404, detail="Document introuvable.")
        return Response(status_code=204)

    @app.get("/documents/{document_id}/file", response_class=FileResponse)
    def document_file(document_id: int, services: Services = Depends(get_services)):
        path = services.document_path(document_id)
        if path is None:
            raise HTTPException(status_code=404, detail="Document introuvable.")
        return FileResponse(
            path,
            media_type="application/pdf",
            filename=path.name,
            content_disposition_type="inline",
        )

    app.state.get_services = get_services
    return app


app = create_app()
