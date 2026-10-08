"""Query embedding and Qdrant-backed vector retrieval."""

from app.embeddings import EmbeddingService
from app.retrieval.models import RetrievalFilters, RetrievedChunk
from app.retrieval.qdrant import QdrantVectorStore
import logging
from time import perf_counter

logger = logging.getLogger(__name__)


class VectorRetriever:
    def __init__(self, embeddings: EmbeddingService | None = None, store: QdrantVectorStore | None = None) -> None:
        self.embeddings = embeddings or EmbeddingService()
        self.store = store or QdrantVectorStore()

    def retrieve(
        self,
        query: str,
        *,
        filters: RetrievalFilters | None = None,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        started = perf_counter()
        query_vector = self.embeddings.embed_query(query)
        results = self.store.search(query_vector, filters=filters, top_k=top_k)
        logger.info("vector retrieval completed", extra={"stage": "vector", "latency_ms": round((perf_counter() - started) * 1000, 2)})
        return results
