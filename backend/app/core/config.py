"""Validated environment-backed application settings."""

from functools import lru_cache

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

    chunk_size: int = Field(default=700, gt=0)
    chunk_overlap: int = Field(default=100, ge=0)
    vector_top_k: int = Field(default=24, gt=0)
    bm25_top_k: int = Field(default=24, gt=0)
    hybrid_top_k: int = Field(default=24, gt=0)
    rerank_top_k: int = Field(default=6, gt=0)
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    prompt_version: str = "v1"
    ragas_enabled: bool = False

    @model_validator(mode="after")
    def validate_chunk_overlap(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return one validated settings object per process."""
    return Settings()
