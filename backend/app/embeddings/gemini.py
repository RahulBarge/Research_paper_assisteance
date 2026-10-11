"""Gemini embeddings behind a retrying, batched service abstraction."""

import logging
import time
from typing import Protocol

from google import genai
from google.genai import types

from app.core.clients import get_gemini_client
from app.core.cache import RedisCacheService, cache_key
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmbeddingModelClient(Protocol):
    def embed_content(self, *, model: str, contents: list[str | types.Content] | str | types.Content, config: object) -> object: ...


class EmbeddingError(RuntimeError):
    """Raised when Gemini cannot produce a valid embedding response."""


class EmbeddingService:
    def __init__(self, client: EmbeddingModelClient | None = None, cache: RedisCacheService | None = None) -> None:
        self.settings = get_settings()
        if client is None:
            try:
                client = get_gemini_client().models
            except RuntimeError as exc:
                raise EmbeddingError("GEMINI_API_KEY is required for embeddings") from exc
        self.client = client
        self.cache = cache or RedisCacheService()

    def embed_text(self, text: str, *, task_type: str = "RETRIEVAL_DOCUMENT", title: str | None = None) -> list[float]:
        vectors = self._request([text], task_type=task_type, title=title)
        return vectors[0]

    def embed_query(self, query: str) -> list[float]:
        key = cache_key(
            "query-embedding",
            {"model": self.settings.gemini_embedding_model, "dimensions": self.settings.embedding_dimensions, "query": query},
        )
        cached = self.cache.get_json(key)
        if isinstance(cached, list) and len(cached) == self.settings.embedding_dimensions:
            return [float(value) for value in cached]
        vector = self.embed_text(query, task_type="RETRIEVAL_QUERY")
        self.cache.set_json(key, vector, self.settings.cache_ttl_seconds)
        return vector

    def embed_documents(self, texts: list[str], *, title: str | None = None) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        batch_size = self.settings.embedding_batch_size
        for offset in range(0, len(texts), batch_size):
            batch = texts[offset : offset + batch_size]
            vectors.extend(self._request(batch, task_type="RETRIEVAL_DOCUMENT", title=title))
        return vectors

    def _request(self, texts: list[str], *, task_type: str, title: str | None) -> list[list[float]]:
        config = types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=self.settings.embedding_dimensions,
            title=title,
        )
        last_error: Exception | None = None
        for attempt in range(self.settings.embedding_retries + 1):
            try:
                # Embedding 2 aggregates multiple strings into one vector. Separate
                # Content objects tell Gemini to return one embedding per chunk.
                if self.settings.gemini_embedding_model.startswith("gemini-embedding-2") and len(texts) > 1:
                    contents: list[str | types.Content] | str | types.Content = [
                        types.Content(parts=[types.Part.from_text(text=text)]) for text in texts
                    ]
                else:
                    contents = texts if len(texts) > 1 else texts[0]
                result = self.client.embed_content(
                    model=self.settings.gemini_embedding_model,
                    contents=contents,
                    config=config,
                )
                embeddings = getattr(result, "embeddings", None)
                if not embeddings or len(embeddings) != len(texts):
                    raise EmbeddingError("Gemini returned an unexpected embedding count")
                vectors = [list(item.values or []) for item in embeddings]
                if any(len(vector) != self.settings.embedding_dimensions for vector in vectors):
                    raise EmbeddingError("Gemini returned an unexpected embedding dimension")
                return vectors
            except EmbeddingError:
                raise
            except Exception as exc:
                last_error = exc
                status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                retryable = status is None or status == 429 or (isinstance(status, int) and status >= 500)
                if not retryable or attempt >= self.settings.embedding_retries:
                    break
                time.sleep(min(0.25 * (2**attempt), 2.0))
        logger.warning("Gemini embedding request failed after retries")
        raise EmbeddingError("Embedding service is temporarily unavailable") from last_error
