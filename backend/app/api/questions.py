"""Question answering API."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.generation.gemini import GenerationError
from app.retrieval.models import RetrievalFilters
from app.schemas.questions import AnswerResponse, QuestionRequest
from app.services.rag import RAGService

router = APIRouter(prefix="/qa", tags=["questions"])


@router.post("/ask", response_model=AnswerResponse)
def ask_question(request: QuestionRequest, session: Session = Depends(get_db)) -> AnswerResponse:
    try:
        service = RAGService()
        filters = RetrievalFilters(document_id=request.document_id, collection_id=request.collection_id)
        return service.ask(request.question.strip(), filters=filters, top_k=request.top_k, session=session)
    except GenerationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Question answering is temporarily unavailable") from exc
