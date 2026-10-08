"""Shared retrieval result and filter types."""

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RetrievalFilters:
    document_id: UUID | None = None
    collection_id: UUID | None = None
    source_type: str | None = None
    page: int | None = None


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    chunk_id: UUID
    document_id: UUID
    score: float
    text: str
    page: int | None = None
    section: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
