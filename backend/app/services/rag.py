"""Public RAG service backed by the typed LangGraph workflow."""

from app.core.config import get_settings
from app.core.constants import INSUFFICIENT_EVIDENCE
from app.generation.gemini import GenerationService
from app.orchestration.workflow import RAGWorkflow
from app.retrieval.models import RetrievalFilters
from app.schemas.questions import AnswerResponse, SourceResponse


class RAGService:
    def __init__(self, retriever=None, generation: GenerationService | None = None, reranker=None) -> None:
        self.retriever = retriever
        self.generation = generation
        self.reranker = reranker

    def ask(
        self,
        question: str,
        *,
        filters: RetrievalFilters | None = None,
        top_k: int | None = None,
        session=None,
        history: list[dict[str, str]] | None = None,
        language: str | None = None,
        event_callback=None,
    ) -> AnswerResponse:
        settings = get_settings()
        workflow = RAGWorkflow(
            retriever=self.retriever,
            reranker=self.reranker,
            generation=self.generation,
        )
        state = workflow.invoke(
            {
                "question": question,
                "filters": filters,
                "top_k": top_k or settings.rerank_top_k,
                "session": session,
                "history": history or [],
                "language": language,
                "event_callback": event_callback,
            }
        )
        return AnswerResponse(
            answer=state.get("answer", INSUFFICIENT_EVIDENCE),
            sources=[SourceResponse(**source) for source in state.get("sources", [])],
            model=settings.gemini_generation_model if state.get("generation_seconds") is not None else None,
            prompt_version=settings.prompt_version if state.get("generation_seconds") is not None else None,
            retrieval_count=len(state.get("candidates", [])),
            generation_seconds=state.get("generation_seconds"),
            rewritten_query=state.get("rewritten_query"),
            query_category=state.get("query_category"),
            removed_claim_count=state.get("removed_claim_count", 0),
        )
