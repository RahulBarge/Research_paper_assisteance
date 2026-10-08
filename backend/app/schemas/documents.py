"""Request and response schemas for document ingestion."""

from uuid import UUID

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
