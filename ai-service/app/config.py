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

    # 10 candidats reclassés : même Recall@5 qu'avec 20, latence divisée par 3 (docs/evaluation.md)
    retrieval_candidates: int = 10
    top_k: int = 5
    reranker_enabled: bool = True
    reranker_model: str = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "openai/gpt-oss-120b"
    llm_timeout_seconds: float = 60.0
    llm_reasoning_effort: str = "low"
    llm_max_tokens: int = 1024

    # Questions en anglais traduites en français avant la recherche (docs/evaluation.md)
    translation_enabled: bool = True
    translation_model: str = "openai/gpt-oss-20b"

    # Cache des réponses (vide = désactivé). 24 h : invalidé dès qu'un document change.
    redis_url: str = ""
    cache_ttl_seconds: int = 86400


@lru_cache
def get_settings() -> Settings:
    return Settings()
