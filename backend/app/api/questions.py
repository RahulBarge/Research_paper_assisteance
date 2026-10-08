"""Question answering API."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.config import get_settings
from app.core.cache import RedisCacheService, cache_key
from app.generation.gemini import GenerationError
from app.models.conversation import Citation, Conversation, Message
from app.models.document import DocumentCollection
from app.models.enums import MessageRole
from app.retrieval.models import RetrievalFilters
from app.schemas.questions import AnswerResponse, QuestionRequest
from app.services.rag import RAGService

router = APIRouter(prefix="/qa", tags=["questions"])


@router.post("/ask", response_model=AnswerResponse)
def ask_question(request: QuestionRequest, session: Session = Depends(get_db)) -> AnswerResponse:
    try:
        service = RAGService()
        conversation = session.get(Conversation, request.conversation_id) if request.conversation_id else None
        if request.conversation_id and conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if conversation and request.collection_id and conversation.collection_id not in {None, request.collection_id}:
            raise HTTPException(status_code=409, detail="Conversation is attached to a different collection")
        collection_id = request.collection_id or (conversation.collection_id if conversation else None)
        if collection_id and session.get(DocumentCollection, collection_id) is None:
            raise HTTPException(status_code=404, detail="Collection not found")
        history: list[dict[str, str]] = []
        if conversation:
            limit = get_settings().conversation_history_messages
            messages = session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.created_at.desc())
                .limit(limit)
            ).all()
            history = [{"role": item.role.value.lower(), "content": item.content} for item in reversed(messages)]
        filters = RetrievalFilters(document_id=request.document_id, collection_id=collection_id)
        settings = get_settings()
        cache = RedisCacheService()
        answer_key = cache_key(
            "answer",
            {
                "question": request.question.strip(),
                "history": history,
                "document_id": request.document_id,
                "collection_id": collection_id,
                "top_k": request.top_k,
                "language": request.language,
                "embedding_model": settings.gemini_embedding_model,
                "generation_model": settings.gemini_generation_model,
                "reranker_model": settings.reranker_model,
                "prompt_version": settings.prompt_version,
            },
        )
        cached = cache.get_json(answer_key) if settings.answer_cache_enabled else None
        if isinstance(cached, dict):
            response = AnswerResponse.model_validate(cached)
        else:
            response = service.ask(
                request.question.strip(),
                filters=filters,
                top_k=request.top_k,
                session=session,
                history=history,
                language=request.language,
            )
            if settings.answer_cache_enabled:
                cache.set_json(answer_key, response.model_dump(mode="json"), settings.cache_ttl_seconds)
        if conversation is None:
            conversation = Conversation(
                collection_id=collection_id,
                title=request.question.strip()[:256],
            )
            session.add(conversation)
            session.flush()
        elif conversation.collection_id is None and collection_id is not None:
            conversation.collection_id = collection_id
        user_message = Message(conversation_id=conversation.id, role=MessageRole.USER, content=request.question.strip())
        assistant_message = Message(
            conversation_id=conversation.id,
            role=MessageRole.ASSISTANT,
            content=response.answer,
            prompt_version=response.prompt_version,
            model_name=response.model,
        )
        session.add_all([user_message, assistant_message])
        session.flush()
        session.add_all(
            [
                Citation(
                    message_id=assistant_message.id,
                    chunk_id=source.chunk_id,
                    position=source.source_number,
                    quote=source.text[:4000],
                    metadata_json={
                        "source_number": source.source_number,
                        "document_id": str(source.document_id),
                        "document_name": source.document_name,
                        "page": source.page,
                        "section": source.section,
                    },
                )
                for source in response.sources
            ]
        )
        response.conversation_id = conversation.id
        session.commit()
        return response
    except GenerationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Question answering is temporarily unavailable") from exc
