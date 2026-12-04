from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration du micro-service IA, lue depuis les variables d'environnement."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://campusbot:campusbot@localhost:5432/campusbot"
    data_dir: str = "../data/raw"

    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    chunk_size: int = 800
    chunk_overlap: int = 150

    retrieval_candidates: int = 20
    top_k: int = 5
    reranker_enabled: bool = False
    reranker_model: str = "BAAI/bge-reranker-base"

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "openai/gpt-oss-120b"
    llm_timeout_seconds: float = 60.0
    llm_reasoning_effort: str = "low"
    llm_max_tokens: int = 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
