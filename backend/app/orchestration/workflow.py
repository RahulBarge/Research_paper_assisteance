"""Typed LangGraph state machine for evidence-grounded question answering."""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.citations import CitationVerifier
from app.core.config import get_settings
from app.core.constants import INSUFFICIENT_EVIDENCE
from app.generation.context import ContextBuilder
from app.generation.gemini import GenerationService
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.models import RetrievalFilters, RetrievedChunk
from app.retrieval.vector import VectorRetriever
from app.reranking.cross_encoder import CrossEncoderReranker
from app.orchestration.query_analysis import QueryAnalysisService


class RAGState(TypedDict, total=False):
    question: str
    history: list[dict[str, str]]
    filters: RetrievalFilters | None
    top_k: int | None
    session: object
    language: str | None
    query_category: str
    rewritten_query: str
    was_rewritten: bool
    candidates: list[RetrievedChunk]
    context: str
    sources: list[dict[str, object]]
    answer: str
    generation_seconds: float | None
    removed_claim_count: int
    quality_status: str


class RAGWorkflow:
    def __init__(
        self,
        *,
        retriever=None,
        reranker=None,
        context_builder: ContextBuilder | None = None,
        generation: GenerationService | None = None,
        query_analysis: QueryAnalysisService | None = None,
        citation_verifier: CitationVerifier | None = None,
    ) -> None:
        self.retriever = retriever
        self.reranker = reranker or CrossEncoderReranker()
        self.context_builder = context_builder or ContextBuilder()
        self.generation = generation
        self.query_analysis = query_analysis or QueryAnalysisService()
        self.citation_verifier = citation_verifier or CitationVerifier()
        graph = StateGraph(RAGState)
        graph.add_node("query_analysis", self._analyze)
        graph.add_node("query_rewrite", self._rewrite)
        graph.add_node("hybrid_retrieval", self._retrieve)
        graph.add_node("reranking", self._rerank)
        graph.add_node("context_construction", self._build_context)
        graph.add_node("answer_generation", self._generate)
        graph.add_node("citation_verification", self._verify)
        graph.add_node("quality_check", self._quality_check)
        graph.add_node("insufficient_evidence", self._insufficient)
        graph.add_edge(START, "query_analysis")
        graph.add_edge("query_analysis", "query_rewrite")
        graph.add_edge("query_rewrite", "hybrid_retrieval")
        graph.add_conditional_edges(
            "hybrid_retrieval",
            lambda state: "insufficient_evidence" if not state.get("candidates") else "reranking",
            {"insufficient_evidence": "insufficient_evidence", "reranking": "reranking"},
        )
        graph.add_edge("reranking", "context_construction")
        graph.add_edge("context_construction", "answer_generation")
        graph.add_edge("answer_generation", "citation_verification")
        graph.add_edge("citation_verification", "quality_check")
        graph.add_conditional_edges(
            "quality_check",
            lambda state: "fallback" if state.get("quality_status") == "insufficient_evidence" else "done",
            {"fallback": "insufficient_evidence", "done": END},
        )
        graph.add_edge("insufficient_evidence", END)
        self.graph = graph.compile()

    @staticmethod
    def _analyze(state: RAGState) -> dict[str, object]:
        return {"query_category": QueryAnalysisService.classify(state["question"]).value}

    def _rewrite(self, state: RAGState) -> dict[str, object]:
        result = self.query_analysis.analyze(state["question"], state.get("history", []))
        return {
            "query_category": result.category.value,
            "rewritten_query": result.rewritten_query,
            "was_rewritten": result.was_rewritten,
        }

    def _retrieve(self, state: RAGState) -> dict[str, object]:
        settings = get_settings()
        retriever = self.retriever
        if retriever is None:
            if state.get("session") is not None:
                retriever = HybridRetriever(state["session"])
            else:
                retriever = VectorRetriever()
        candidates = retriever.retrieve(
            state.get("rewritten_query", state["question"]),
            filters=state.get("filters"),
            top_k=settings.hybrid_top_k,
        )
        return {"candidates": candidates}

    def _rerank(self, state: RAGState) -> dict[str, object]:
        limit = state.get("top_k") or get_settings().rerank_top_k
        candidates = self.reranker.rerank(state["question"], state.get("candidates", []), top_k=limit)
        return {"candidates": candidates}

    def _build_context(self, state: RAGState) -> dict[str, object]:
        context, sources = self.context_builder.build(state.get("candidates", []))
        return {"context": context, "sources": sources}

    def _generate(self, state: RAGState) -> dict[str, object]:
        generation = self.generation or GenerationService()
        answer, latency = generation.generate(
            state["question"],
            state.get("context", ""),
            language=state.get("language"),
            history=state.get("history", []),
        )
        return {"answer": answer, "generation_seconds": latency}

    def _verify(self, state: RAGState) -> dict[str, object]:
        verification = self.citation_verifier.verify(state.get("answer", ""), state.get("sources", []))
        return {
            "answer": verification.answer,
            "sources": verification.sources,
            "removed_claim_count": verification.removed_claim_count,
        }

    @staticmethod
    def _quality_check(state: RAGState) -> dict[str, object]:
        answer = state.get("answer", "")
        status = "insufficient_evidence" if answer == INSUFFICIENT_EVIDENCE else "verified"
        return {"quality_status": status}

    @staticmethod
    def _insufficient(state: RAGState) -> dict[str, object]:
        return {
            "answer": INSUFFICIENT_EVIDENCE,
            "sources": [],
            "removed_claim_count": state.get("removed_claim_count", 0),
            "generation_seconds": None,
            "quality_status": "insufficient_evidence",
        }

    def invoke(self, state: RAGState) -> RAGState:
        return self.graph.invoke(state)
