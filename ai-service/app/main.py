"""Micro-service IA de CampusBot (FastAPI). Documentation interactive : /docs"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from pgvector.psycopg import register_vector
from psycopg_pool import ConnectionPool

from app.config import Settings, get_settings
from app.embeddings import CrossEncoderReranker, SentenceTransformerEmbedder
from app.llm import LLMClient
from app.rag import RagService, ingest_directory
from app.repository import Repository
from app.retrieval import HybridRetriever, LexicalIndex
from app.schemas import AskRequest, AskResponse, DocumentOut, IngestResponse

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
        llm = LLMClient(
            settings.llm_base_url,
            settings.llm_api_key,
            settings.llm_model,
            settings.llm_timeout_seconds,
        )
        self.rag = RagService(self.retriever, llm)

    def refresh_lexical_index(self) -> None:
        self.retriever.lexical = LexicalIndex(self.repository.lexical_corpus())

    def ingest(self) -> IngestResponse:
        s = self.settings
        result = ingest_directory(
            self.repository, self.embedder, Path(s.data_dir), s.chunk_size, s.chunk_overlap
        )
        if result.indexed:
            self.refresh_lexical_index()
        return result

    def close(self) -> None:
        self.pool.close()


def create_app(init_services: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if init_services:
            app.state.services = Services(get_settings())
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
        return services.rag.ask(payload.question, payload.top_k)

    @app.post("/ingest", response_model=IngestResponse)
    def ingest(services: Services = Depends(get_services)) -> IngestResponse:
        try:
            return services.ingest()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/documents", response_model=list[DocumentOut])
    def documents(services: Services = Depends(get_services)) -> list[DocumentOut]:
        return services.repository.list_documents()

    app.state.get_services = get_services
    return app


app = create_app()
