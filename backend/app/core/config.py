"""Validated environment-backed application settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings shared by backend modules; secrets are never serialized here."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    cors_allowed_origins: list[str] = ["http://localhost:3000"]

    gemini_api_key: SecretStr | None = None
    gemini_generation_model: str = "gemini-3.8-flash"
    gemini_embedding_model: str = "gemini-embedding-2"

    database_url: str = "postgresql+psycopg://researchgpt:researchgpt@localhost:5432/researchgpt"
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    database_pool_size: int = Field(default=5, gt=0)
    database_max_overflow: int = Field(default=10, ge=0)
    database_connect_timeout_seconds: int = Field(default=3, gt=0)
    redis_timeout_seconds: float = Field(default=2.0, gt=0)
    qdrant_timeout_seconds: float = Field(default=2.0, gt=0)
    upload_storage_dir: Path = Path("data/uploads")
    max_document_size_bytes: int = Field(default=25 * 1024 * 1024, gt=0)
    web_fetch_timeout_seconds: float = Field(default=10.0, gt=0)
    embedding_dimensions: int = Field(default=768, gt=0, le=3072)
    embedding_batch_size: int = Field(default=32, gt=0, le=128)
    embedding_retries: int = Field(default=3, ge=0, le=10)
    qdrant_collection_name: str = "researchgpt_chunks"

    chunk_size: int = Field(default=700, gt=0)
    chunk_overlap: int = Field(default=100, ge=0)
    vector_top_k: int = Field(default=24, gt=0)
    bm25_top_k: int = Field(default=24, gt=0)
    bm25_k1: float = Field(default=1.5, gt=0)
    bm25_b: float = Field(default=0.75, ge=0, le=1)
    hybrid_top_k: int = Field(default=24, gt=0)
    rerank_top_k: int = Field(default=6, gt=0)
    hybrid_vector_weight: float = Field(default=0.5, ge=0, le=1)
    context_token_limit: int = Field(default=6000, gt=0)
    conversation_history_messages: int = Field(default=8, gt=0, le=40)
    cache_ttl_seconds: int = Field(default=900, gt=0)
    answer_cache_enabled: bool = True
    rate_limit_enabled: bool = True
    rate_limit_requests: int = Field(default=120, gt=0)
    rate_limit_window_seconds: int = Field(default=60, gt=0)
    evaluation_recall_threshold: float = Field(default=0.8, ge=0, le=1)
    ragas_faithfulness_threshold: float = Field(default=0.75, ge=0, le=1)
    ragas_answer_relevance_threshold: float = Field(default=0.7, ge=0, le=1)
    ragas_context_relevance_threshold: float = Field(default=0.7, ge=0, le=1)
    ragas_context_recall_threshold: float = Field(default=0.7, ge=0, le=1)
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    prompt_version: str = "v2"
    query_rewrite_prompt_version: str = "v1"
    ragas_enabled: bool = False

    @model_validator(mode="after")
    def validate_chunk_overlap(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        if self.app_env.strip().lower() == "production":
            if "database_url" not in self.model_fields_set or not self.database_url.strip():
                raise ValueError("DATABASE_URL must be explicitly configured when APP_ENV=production")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return one validated settings object per process."""
    return Settings()
