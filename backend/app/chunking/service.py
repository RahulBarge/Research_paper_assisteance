"""Approximate model-token chunking that respects section and paragraph boundaries."""

from dataclasses import dataclass
import re
from uuid import UUID, NAMESPACE_URL, uuid5

from app.core.config import get_settings
from app.ingestion.parsers import ParsedDocument

TOKEN_PATTERN = re.compile(r"\w+|[^\w\s]", re.UNICODE)


@dataclass(frozen=True, slots=True)
class Chunk:
    id: UUID
    document_id: UUID
    chunk_index: int
    text: str
    page_number: int | None
    section: str | None
    subsection: str | None
    source_type: str
    metadata: dict[str, object]
    token_count: int


def _ranges(text: str, limit: int, overlap: int) -> list[tuple[int, int]]:
    tokens = list(TOKEN_PATTERN.finditer(text))
    if not tokens:
        return []
    paragraph_breaks = {
        index
        for index in range(1, len(tokens))
        if re.search(r"\n\s*\n", text[tokens[index - 1].end() : tokens[index].start()])
    }
    ranges: list[tuple[int, int]] = []
    start = 0
    while start < len(tokens):
        end = min(start + limit, len(tokens))
        if end < len(tokens):
            minimum = start + max(1, limit // 2)
            options = [point for point in paragraph_breaks if minimum <= point <= end]
            if options:
                end = max(options)
        if end <= start:
            end = min(start + limit, len(tokens))
        ranges.append((tokens[start].start(), tokens[end - 1].end()))
        if end == len(tokens):
            break
        next_start = max(start + 1, end - overlap)
        start = next_start
    return ranges


def chunk_document(
    parsed: ParsedDocument,
    document_id: UUID,
    *,
    document_name: str,
    collection_id: UUID | None = None,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[Chunk]:
    """Create stable, section-preserving chunks with metadata for retrieval."""
    settings = get_settings()
    size = chunk_size or settings.chunk_size
    overlap = settings.chunk_overlap if chunk_overlap is None else chunk_overlap
    if size < 1 or overlap < 0 or overlap >= size:
        raise ValueError("Chunk overlap must be nonnegative and smaller than chunk size")
    result: list[Chunk] = []
    for section in parsed.sections:
        text = section.text.strip()
        for start, end in _ranges(text, size, overlap):
            value = text[start:end].strip()
            if not value:
                continue
            index = len(result)
            chunk_id = uuid5(NAMESPACE_URL, f"researchgpt:{document_id}:{index}:{value}")
            metadata: dict[str, object] = {
                "document_id": str(document_id),
                "document_name": document_name,
                "collection_id": str(collection_id) if collection_id else None,
                "chunk_id": str(chunk_id),
                "source_type": parsed.source_type,
                "page": section.page_number,
                "section": section.section,
                "subsection": section.subsection,
                **section.metadata,
                **parsed.metadata,
            }
            result.append(
                Chunk(
                    id=chunk_id,
                    document_id=document_id,
                    chunk_index=index,
                    text=value,
                    page_number=section.page_number,
                    section=section.section,
                    subsection=section.subsection,
                    source_type=parsed.source_type,
                    metadata=metadata,
                    token_count=len(TOKEN_PATTERN.findall(value)),
                )
            )
    return result
