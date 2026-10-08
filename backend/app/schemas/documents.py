"""Request and response schemas for document ingestion."""

from uuid import UUID

from datetime import datetime
from pydantic import AnyHttpUrl, BaseModel, ConfigDict


class WebDocumentRequest(BaseModel):
    url: AnyHttpUrl
    collection_id: UUID | None = None


class DocumentIngestResponse(BaseModel):
    document_id: UUID
    processing_job_id: UUID
    filename: str
    title: str | None
    source_type: str
    status: str
    section_count: int
    chunk_count: int
    character_count: int


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    document_id: str
    filename: str
    title: str | None
    source_type: str
    source_uri: str | None
    status: str
    error_message: str | None
    collection_id: str | None
    created_at: datetime
    chunk_count: int = 0
