"""Rank-normalized hybrid fusion of dense and lexical retrieval candidates."""

from dataclasses import replace

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.retrieval.bm25 import BM25Retriever
from app.retrieval.models import RetrievalFilters, RetrievedChunk
from app.retrieval.vector import VectorRetriever


def _normalize(results: list[RetrievedChunk]) -> dict[object, float]:
    if not results:
        return {}
    scores = [chunk.score for chunk in results]
    low, high = min(scores), max(scores)
    if high == low:
        return {chunk.chunk_id: 1.0 for chunk in results}
    return {chunk.chunk_id: (chunk.score - low) / (high - low) for chunk in results}


class HybridRetriever:
    """Fuse BM25 and vector scores with configurable min-max normalization."""

    def __init__(
        self,
        session: Session,
        *,
        vector_retriever: VectorRetriever | None = None,
        bm25_retriever: BM25Retriever | None = None,
    ) -> None:
        self.settings = get_settings()
        self.vector = vector_retriever or VectorRetriever()
        self.bm25 = bm25_retriever or BM25Retriever(session)

    def retrieve(
        self,
        query: str,
        *,
        filters: RetrievalFilters | None = None,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        candidate_count = self.settings.hybrid_top_k
        vector_results = self.vector.retrieve(query, filters=filters, top_k=candidate_count)
        lexical_results = self.bm25.retrieve(query, filters=filters, top_k=candidate_count)
        vector_scores = _normalize(vector_results)
        lexical_scores = _normalize(lexical_results)
        vector_weight = self.settings.hybrid_vector_weight
        lexical_weight = 1.0 - vector_weight
        merged: dict[object, RetrievedChunk] = {}
        for chunk in [*vector_results, *lexical_results]:
            merged.setdefault(chunk.chunk_id, chunk)
        fused = [
            replace(
                chunk,
                score=vector_weight * vector_scores.get(chunk_id, 0.0)
                + lexical_weight * lexical_scores.get(chunk_id, 0.0),
            )
            for chunk_id, chunk in merged.items()
        ]
        fused.sort(key=lambda chunk: chunk.score, reverse=True)
        return fused[: (top_k or candidate_count)]
