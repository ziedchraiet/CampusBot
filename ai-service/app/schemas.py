from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=10)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("La question doit contenir au moins 3 caractères.")
        return value


class Source(BaseModel):
    chunk_id: int
    document: str
    filename: str
    page: int
    excerpt: str
    score: float


class Trace(BaseModel):
    """Mesures d'une requête : temps (ms) et jetons consommés."""

    model: str | None = None
    retrieval_ms: float
    ttft_ms: float | None = None
    generation_ms: float = 0.0
    total_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached: bool = False  # réponse servie par le cache Redis, sans appel au LLM


class AskResponse(BaseModel):
    answer: str
    found: bool
    sources: list[Source]
    trace: Trace | None = None


class SkippedFile(BaseModel):
    filename: str
    reason: str


class IngestResponse(BaseModel):
    indexed: list[str]
    skipped: list[SkippedFile]
    chunks: int


class DocumentOut(BaseModel):
    id: int
    title: str
    filename: str
    pages: int
    chunks: int
    updated_at: datetime | None = None


class UploadResponse(BaseModel):
    filename: str
    status: Literal["indexed", "unchanged"]
    chunks: int
