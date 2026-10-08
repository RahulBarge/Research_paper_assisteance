"""Question and answer API schemas."""

from uuid import UUID

from pydantic import BaseModel, Field


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    document_id: UUID | None = None
    collection_id: UUID | None = None
    conversation_id: UUID | None = None
    language: str | None = Field(default=None, max_length=64)
    top_k: int | None = Field(default=None, ge=1, le=50)


class SourceResponse(BaseModel):
    source_number: int
    chunk_id: UUID
    document_id: UUID
    document_name: str
    page: int | None
    section: str | None
    text: str
    score: float
    metadata: dict[str, object]


class AnswerResponse(BaseModel):
    answer: str
    sources: list[SourceResponse]
    model: str | None = None
    prompt_version: str | None = None
    retrieval_count: int = 0
    generation_seconds: float | None = None
    conversation_id: UUID | None = None
    rewritten_query: str | None = None
    query_category: str | None = None
    removed_claim_count: int = 0
