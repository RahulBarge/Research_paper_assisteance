"""Question answering API."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from queue import Queue
from threading import Thread
import json
import logging
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db, get_session_factory
from app.core.observability import request_id_var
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
logger = logging.getLogger(__name__)


@router.post("/stream")
def stream_question(request: QuestionRequest) -> StreamingResponse:
    """Stream verified answer sentences as SSE events, followed by citations."""
    request_id = request_id_var.get()

    def events():
        queue: Queue[tuple[str, object] | None] = Queue()

        def emit(kind: str, value: object) -> None:
            queue.put((kind, value))

        def run() -> None:
            request_token = request_id_var.set(request_id)
            try:
                with get_session_factory()() as session:
                    service = RAGService()
                    conversation = session.get(Conversation, request.conversation_id) if request.conversation_id else None
                    if request.conversation_id and conversation is None:
                        raise HTTPException(status_code=404, detail="Conversation not found")
                    if conversation and request.collection_id and conversation.collection_id not in {None, request.collection_id}:
                        raise HTTPException(status_code=409, detail="Conversation is attached to a different collection")
                    collection_id = request.collection_id or (conversation.collection_id if conversation else None)
                    if collection_id and session.get(DocumentCollection, collection_id) is None:
                        raise HTTPException(status_code=404, detail="Collection not found")
                    history = []
                    if conversation:
                        messages = session.scalars(
                            select(Message).where(Message.conversation_id == conversation.id)
                            .order_by(Message.created_at.desc()).limit(get_settings().conversation_history_messages)
                        ).all()
                        history = [{"role": item.role.value.lower(), "content": item.content} for item in reversed(messages)]
                    response = service.ask(
                        request.question.strip(), filters=RetrievalFilters(document_id=request.document_id, collection_id=collection_id),
                        top_k=request.top_k, session=session, history=history, language=request.language, event_callback=emit,
                    )
                    if conversation is None:
                        conversation = Conversation(collection_id=collection_id, title=request.question.strip()[:256])
                        session.add(conversation)
                        session.flush()
                    elif conversation.collection_id is None and collection_id is not None:
                        conversation.collection_id = collection_id
                    user_message = Message(conversation_id=conversation.id, role=MessageRole.USER, content=request.question.strip())
                    assistant_message = Message(
                        conversation_id=conversation.id, role=MessageRole.ASSISTANT, content=response.answer,
                        prompt_version=response.prompt_version, model_name=response.model,
                    )
                    session.add_all([user_message, assistant_message])
                    session.flush()
                    session.add_all([Citation(
                        message_id=assistant_message.id, chunk_id=source.chunk_id, position=source.source_number,
                        quote=source.text[:4000], metadata_json={
                            "source_number": source.source_number, "document_id": str(source.document_id),
                            "document_name": source.document_name, "page": source.page, "section": source.section,
                        },
                    ) for source in response.sources])
                    response.conversation_id = conversation.id
                    session.commit()
                    logger.info("streamed conversation turn stored", extra={"conversation_id": str(conversation.id)})
                    emit("final", response.model_dump(mode="json"))
            except HTTPException as exc:
                emit("error", {"detail": exc.detail, "status": exc.status_code})
            except GenerationError:
                emit("error", {"detail": "Answer generation is temporarily unavailable", "status": 503})
            except Exception:
                emit("error", {"detail": "Question answering is temporarily unavailable", "status": 503})
            finally:
                request_id_var.reset(request_token)
                queue.put(None)

        Thread(target=run, daemon=True).start()
        while True:
            item = queue.get()
            if item is None:
                break
            kind, value = item
            if kind == "token":
                yield f"data: {json.dumps({'text': value}, ensure_ascii=False)}\n\n"
            elif kind == "stage":
                yield f"event: stage\ndata: {json.dumps({'stage': value})}\n\n"
            elif kind == "final":
                yield f"event: final\ndata: {json.dumps(value, ensure_ascii=False)}\n\n"
            elif kind == "error":
                yield f"event: error\ndata: {json.dumps(value, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive",
    })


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
                "query_rewrite_prompt_version": settings.query_rewrite_prompt_version,
                "vector_top_k": settings.vector_top_k,
                "bm25_top_k": settings.bm25_top_k,
                "bm25_k1": settings.bm25_k1,
                "bm25_b": settings.bm25_b,
                "hybrid_top_k": settings.hybrid_top_k,
                "hybrid_vector_weight": settings.hybrid_vector_weight,
                "rerank_top_k": settings.rerank_top_k,
                "context_token_limit": settings.context_token_limit,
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
        logger.info("conversation turn stored", extra={"conversation_id": str(conversation.id)})
        return response
    except GenerationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Question answering is temporarily unavailable") from exc
