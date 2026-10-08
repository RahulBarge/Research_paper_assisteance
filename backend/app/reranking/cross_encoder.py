"""Configurable cross-encoder reranking with a safe hybrid-rank fallback."""

import logging
from typing import Protocol

from app.core.config import get_settings
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.models import RetrievalFilters, RetrievedChunk

logger = logging.getLogger(__name__)


class CrossEncoderModel(Protocol):
    def predict(self, pairs: list[tuple[str, str]], **kwargs) -> object: ...


class CrossEncoderReranker:
    def __init__(self, model: CrossEncoderModel | None = None) -> None:
        self.settings = get_settings()
        self.model = model

    def _load_model(self) -> CrossEncoderModel:
        if self.model is None:
            from sentence_transformers import CrossEncoder

            self.model = CrossEncoder(self.settings.reranker_model, device="cpu")
        return self.model

    def rerank(self, query: str, candidates: list[RetrievedChunk], *, top_k: int | None = None) -> list[RetrievedChunk]:
        limit = top_k or self.settings.rerank_top_k
        if not candidates:
            return []
        try:
            scores = self._load_model().predict(
                [(query, candidate.text) for candidate in candidates],
                batch_size=16,
                show_progress_bar=False,
            )
            values = [float(score) for score in scores]
            if len(values) != len(candidates):
                raise ValueError("Reranker returned an unexpected score count")
            ranked = sorted(
                zip(candidates, values, strict=True),
                key=lambda item: item[1],
                reverse=True,
            )
            return [
                RetrievedChunk(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    score=score,
                    text=chunk.text,
                    page=chunk.page,
                    section=chunk.section,
                    metadata=chunk.metadata,
                )
                for chunk, score in ranked[:limit]
            ]
        except Exception:
            logger.warning("Cross-encoder reranking failed; using hybrid order")
            return candidates[:limit]


class HybridRerankingRetriever:
    def __init__(
        self,
        session,
        *,
        hybrid: HybridRetriever | None = None,
        reranker: CrossEncoderReranker | None = None,
    ) -> None:
        self.settings = get_settings()
        self.hybrid = hybrid or HybridRetriever(session)
        self.reranker = reranker or CrossEncoderReranker()

    def retrieve(
        self,
        query: str,
        *,
        filters: RetrievalFilters | None = None,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        candidates = self.hybrid.retrieve(query, filters=filters, top_k=self.settings.hybrid_top_k)
        return self.reranker.rerank(query, candidates, top_k=top_k or self.settings.rerank_top_k)
