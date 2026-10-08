"""Conversation history API for the research workspace."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.conversation import Citation, Conversation, Message

router = APIRouter(prefix="/conversations", tags=["conversations"])


class ConversationSummary(BaseModel):
    id: UUID
    title: str | None
    collection_id: UUID | None
    updated_at: datetime


class ConversationMessage(BaseModel):
    id: UUID
    role: str
    content: str
    created_at: datetime
    sources: list[dict[str, object]] = Field(default_factory=list)


class ConversationDetail(ConversationSummary):
    messages: list[ConversationMessage]


@router.get("", response_model=list[ConversationSummary])
def list_conversations(
    session: Session = Depends(get_db), limit: int = Query(default=100, ge=1, le=500), offset: int = Query(default=0, ge=0)
) -> list[ConversationSummary]:
    conversations = session.scalars(
        select(Conversation).order_by(Conversation.updated_at.desc()).offset(offset).limit(limit)
    ).all()
    return [ConversationSummary(id=row.id, title=row.title, collection_id=row.collection_id, updated_at=row.updated_at) for row in conversations]


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: UUID, session: Session = Depends(get_db)) -> ConversationDetail:
    conversation = session.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = session.scalars(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at.asc())
    ).all()
    result = []
    for message in messages:
        citations = session.scalars(select(Citation).where(Citation.message_id == message.id).order_by(Citation.position)).all()
        result.append(ConversationMessage(
            id=message.id, role=message.role.value.lower(), content=message.content, created_at=message.created_at,
            sources=[{**citation.metadata_json, "text": citation.quote or ""} for citation in citations],
        ))
    return ConversationDetail(
        id=conversation.id, title=conversation.title, collection_id=conversation.collection_id,
        updated_at=conversation.updated_at, messages=result,
    )
