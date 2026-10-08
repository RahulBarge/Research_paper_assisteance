"""Baseline vector-retrieval RAG service."""

from app.core.config import get_settings
from app.generation.context import build_context
from app.generation.gemini import GenerationService
from app.retrieval.models import RetrievalFilters
from app.retrieval.vector import VectorRetriever
from app.reranking.cross_encoder import HybridRerankingRetriever
from app.schemas.questions import AnswerResponse, SourceResponse

INSUFFICIENT_EVIDENCE = "The available sources do not provide enough evidence to answer this confidently."


class RAGService:
    def __init__(self, retriever: VectorRetriever | None = None, generation: GenerationService | None = None) -> None:
        self.retriever = retriever
        self.generation = generation

    def ask(
        self,
        question: str,
        *,
        filters: RetrievalFilters | None = None,
        top_k: int | None = None,
        session=None,
    ) -> AnswerResponse:
        settings = get_settings()
        retriever = self.retriever or (
            HybridRerankingRetriever(session) if session is not None else VectorRetriever()
        )
        chunks = retriever.retrieve(question, filters=filters, top_k=top_k or settings.hybrid_top_k)
        if not chunks:
            return AnswerResponse(answer=INSUFFICIENT_EVIDENCE, sources=[], retrieval_count=0)
        context, source_data = build_context(chunks)
        generation = self.generation or GenerationService()
        answer, latency = generation.generate(question, context)
        return AnswerResponse(
            answer=answer,
            sources=[SourceResponse(**source) for source in source_data],
            model=settings.gemini_generation_model,
            prompt_version=settings.prompt_version,
            retrieval_count=len(chunks),
            generation_seconds=latency,
        )
