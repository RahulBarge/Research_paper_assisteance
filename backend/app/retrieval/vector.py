"""Query embedding and Qdrant-backed vector retrieval."""

from app.embeddings import EmbeddingService
from app.retrieval.models import RetrievalFilters, RetrievedChunk
from app.retrieval.qdrant import QdrantVectorStore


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
        query_vector = self.embeddings.embed_query(query)
        return self.store.search(query_vector, filters=filters, top_k=top_k)
