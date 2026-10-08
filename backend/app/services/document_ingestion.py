"""Persist parsed document metadata and extracted text artifacts."""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid4
from pathlib import PurePath
import logging
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.chunking import Chunk, chunk_document
from app.core.cache import RedisCacheService
from app.core.config import get_settings
from app.ingestion.parsers import ParsedDocument
from app.models.document import Document, DocumentChunk, ProcessingJob
from app.models.enums import JobStatus, ProcessingStatus
from app.schemas.documents import DocumentIngestResponse

logger = logging.getLogger(__name__)


def persist_parsed_document(
    session: Session,
    parsed: ParsedDocument,
    *,
    filename: str,
    content: bytes,
    collection_id: UUID | None = None,
    source_uri: str | None = None,
) -> DocumentIngestResponse:
    settings = get_settings()
    document_id, job_id = uuid4(), uuid4()
    document_dir = settings.upload_storage_dir / str(document_id)
    text_path = document_dir / "extracted.txt"
    safe_filename = PurePath(filename.replace("\\", "/")).name or "source.bin"
    source_path = document_dir / safe_filename
    document = Document(
        id=document_id,
        collection_id=collection_id,
        filename=filename,
        title=parsed.title[:1024],
        source_type=parsed.source_type,
        source_uri=source_uri,
        storage_uri=str(source_path),
        content_hash=sha256(content).hexdigest(),
        size_bytes=len(content),
        status=ProcessingStatus.PROCESSING,
        metadata_json={**parsed.metadata, "extracted_text_uri": str(text_path)},
    )
    job = ProcessingJob(
        id=job_id,
        document_id=document_id,
        status=JobStatus.RUNNING,
        stage="chunking",
        started_at=datetime.now(UTC),
    )
    chunks = chunk_document(
        parsed,
        document_id,
        document_name=filename,
        collection_id=collection_id,
    )
    chunk_rows = [
        DocumentChunk(
            id=chunk.id,
            document_id=document_id,
            chunk_index=chunk.chunk_index,
            text=chunk.text,
            page_number=chunk.page_number,
            section=chunk.section,
            subsection=chunk.subsection,
            source_type=chunk.source_type,
            metadata_json=chunk.metadata,
        )
        for chunk in chunks
    ]
    try:
        document_dir.mkdir(parents=True, exist_ok=False)
        source_path.write_bytes(content)
        text_path.write_text(parsed.text, encoding="utf-8")
        session.add_all([document, job, *chunk_rows])
        session.commit()
    except Exception:
        session.rollback()
        if document_dir.exists():
            for path in document_dir.iterdir():
                path.unlink(missing_ok=True)
            document_dir.rmdir()
        raise
    return DocumentIngestResponse(
        document_id=document_id,
        processing_job_id=job_id,
        filename=filename,
        title=parsed.title,
        source_type=parsed.source_type,
        status=ProcessingStatus.PROCESSING.value,
        section_count=len(parsed.sections),
        chunk_count=len(chunks),
        character_count=len(parsed.text),
    )


class DocumentIndexingError(RuntimeError):
    """Raised when external embedding or vector indexing fails."""


def index_document(session: Session, document_id: UUID, *, embeddings=None, store=None) -> None:
    """Embed persisted chunks, index them in Qdrant, and advance processing state."""
    started = perf_counter()
    document = session.get(Document, document_id)
    chunks = list(
        session.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == document_id).order_by(DocumentChunk.chunk_index)
        ).all()
    )
    job = session.scalar(
        select(ProcessingJob).where(ProcessingJob.document_id == document_id).order_by(ProcessingJob.created_at.desc())
    )
    if document is None or job is None or not chunks:
        raise ValueError("Document is missing or contains no chunks")
    try:
        from app.embeddings import EmbeddingService
        from app.retrieval.qdrant import QdrantVectorStore

        embeddings = embeddings or EmbeddingService()
        store = store or QdrantVectorStore()
        document.status = ProcessingStatus.EMBEDDING
        job.status = JobStatus.RUNNING
        job.stage = "embedding"
        RedisCacheService().set_temporary_state(str(job.id), {"document_id": str(document_id), "stage": "embedding"})
        session.commit()

        stage_started = perf_counter()
        vectors = embeddings.embed_documents([chunk.text for chunk in chunks], title=document.title or document.filename)
        logger.info("document embedding completed", extra={"document_id": str(document_id), "stage": "embedding", "latency_ms": round((perf_counter() - stage_started) * 1000, 2)})
        index_chunks = [
            Chunk(
                id=chunk.id,
                document_id=chunk.document_id,
                chunk_index=chunk.chunk_index,
                text=chunk.text,
                page_number=chunk.page_number,
                section=chunk.section,
                subsection=chunk.subsection,
                source_type=chunk.source_type,
                metadata=chunk.metadata_json,
                token_count=0,
            )
            for chunk in chunks
        ]
        document.status = ProcessingStatus.INDEXING
        job.stage = "indexing"
        RedisCacheService().set_temporary_state(str(job.id), {"document_id": str(document_id), "stage": "indexing"})
        session.commit()
        stage_started = perf_counter()
        store.upsert_chunks(index_chunks, vectors)
        logger.info("document indexing completed", extra={"document_id": str(document_id), "stage": "qdrant_index", "latency_ms": round((perf_counter() - stage_started) * 1000, 2)})

        document.status = ProcessingStatus.READY
        document.error_message = None
        job.status = JobStatus.SUCCEEDED
        job.stage = "ready"
        job.error_message = None
        job.finished_at = datetime.now(UTC)
        session.commit()
        RedisCacheService().set_temporary_state(str(job.id), {"document_id": str(document_id), "stage": "ready"})
        RedisCacheService().invalidate_answers()
        logger.info("document processing completed", extra={"document_id": str(document_id), "stage": "complete", "latency_ms": round((perf_counter() - started) * 1000, 2)})
    except Exception as exc:
        session.rollback()
        document = session.get(Document, document_id)
        job = session.scalar(
            select(ProcessingJob).where(ProcessingJob.document_id == document_id).order_by(ProcessingJob.created_at.desc())
        )
        if document is not None:
            document.status = ProcessingStatus.FAILED
            document.error_message = "Embedding or vector indexing failed"
        if job is not None:
            job.status = JobStatus.FAILED
            job.stage = "failed"
            job.error_message = "Embedding or vector indexing failed"
            job.finished_at = datetime.now(UTC)
        session.commit()
        if job is not None:
            RedisCacheService().set_temporary_state(str(job.id), {"document_id": str(document_id), "stage": "failed"})
        RedisCacheService().invalidate_answers()
        raise DocumentIndexingError("Document could not be indexed") from exc
