"""Document upload and web ingestion endpoints."""

from urllib.parse import urlsplit
from uuid import UUID
from pathlib import Path
import shutil

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, Query
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.ingestion.parsers import get_parser
from app.ingestion.parsers.web import WebParser
from app.models.document import Document
from app.models.document import DocumentChunk
from app.models.enums import ProcessingStatus
from app.schemas.documents import DocumentIngestResponse, DocumentSummary, WebDocumentRequest
from app.services.document_ingestion import DocumentIndexingError, index_document, persist_parsed_document
from app.retrieval.qdrant import QdrantVectorStore
from app.core.cache import RedisCacheService

router = APIRouter(prefix="/documents", tags=["documents"])
SUPPORTED_TYPES = {"pdf", "md", "markdown", "txt"}


@router.get("", response_model=list[DocumentSummary])
def list_documents(
    session: Session = Depends(get_db), collection_id: UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500), offset: int = Query(default=0, ge=0),
) -> list[DocumentSummary]:
    statement = select(Document).order_by(Document.created_at.desc()).offset(offset).limit(limit)
    if collection_id:
        statement = statement.where(Document.collection_id == collection_id)
    rows = session.scalars(statement).all()
    counts = dict(session.execute(
        select(Document.id, func.count(DocumentChunk.id)).outerjoin(DocumentChunk)
        .where(Document.id.in_([row.id for row in rows])).group_by(Document.id)
    ).all()) if rows else {}
    return [DocumentSummary(
        document_id=str(row.id), filename=row.filename, title=row.title, source_type=row.source_type,
        source_uri=row.source_uri, status=row.status.value, error_message=row.error_message,
        collection_id=str(row.collection_id) if row.collection_id else None, created_at=row.created_at,
        chunk_count=int(counts.get(row.id, 0)),
    ) for row in rows]


@router.get("/{document_id}", response_model=DocumentSummary)
def get_document(document_id: UUID, session: Session = Depends(get_db)) -> DocumentSummary:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    count = session.scalar(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == document_id)) or 0
    return DocumentSummary(
        document_id=str(document.id), filename=document.filename, title=document.title, source_type=document.source_type,
        source_uri=document.source_uri, status=document.status.value, error_message=document.error_message,
        collection_id=str(document.collection_id) if document.collection_id else None, created_at=document.created_at,
        chunk_count=int(count),
    )


@router.get("/{document_id}/file")
def get_document_file(document_id: UUID, session: Session = Depends(get_db)) -> FileResponse:
    document = session.get(Document, document_id)
    if document is None or not document.storage_uri:
        raise HTTPException(status_code=404, detail="Document file not found")
    path = Path(document.storage_uri).resolve()
    root = get_settings().upload_storage_dir.resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Document file not found")
    return FileResponse(path, media_type="application/pdf" if path.suffix.lower() == ".pdf" else "application/octet-stream", filename=path.name, content_disposition_type="inline")


@router.get("/{document_id}/text", response_class=PlainTextResponse)
def get_document_text(document_id: UUID, session: Session = Depends(get_db)) -> PlainTextResponse:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    extracted_uri = document.metadata_json.get("extracted_text_uri")
    if not isinstance(extracted_uri, str):
        raise HTTPException(status_code=404, detail="Extracted text not found")
    path = Path(extracted_uri).resolve()
    root = get_settings().upload_storage_dir.resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Extracted text not found")
    return PlainTextResponse(path.read_text(encoding="utf-8"))


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: UUID, session: Session = Depends(get_db)) -> None:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    try:
        QdrantVectorStore().delete_document(document_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Document vectors could not be removed; try again") from exc
    storage_uri = document.storage_uri
    session.delete(document)
    session.commit()
    if storage_uri:
        path = Path(storage_uri).resolve()
        root = get_settings().upload_storage_dir.resolve()
        if root in path.parents:
            shutil.rmtree(path.parent, ignore_errors=True)
    RedisCacheService().invalidate_answers()


async def _read_bounded(file: UploadFile, limit: int) -> bytes:
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(status_code=413, detail="Document exceeds the configured size limit")
    return content


@router.post("/upload", response_model=DocumentIngestResponse, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    collection_id: str | None = None,
    session: Session = Depends(get_db),
) -> DocumentIngestResponse:
    settings = get_settings()
    original_name = (file.filename or "").replace("\\", "/").split("/")[-1]
    extension = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
    if extension not in SUPPORTED_TYPES:
        raise HTTPException(status_code=415, detail="Unsupported document format")
    content = await _read_bounded(file, settings.max_document_size_bytes)
    if not content:
        raise HTTPException(status_code=422, detail="Document is empty")
    if extension == "pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=422, detail="File does not contain a valid PDF signature")
    if extension != "pdf":
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=422, detail="Text documents must use UTF-8 encoding") from exc

    try:
        collection_uuid = UUID(collection_id) if collection_id else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid collection ID") from exc
    parser = get_parser(original_name)
    try:
        parsed = parser.parse(content, filename=original_name)
        response = persist_parsed_document(
            session,
            parsed,
            filename=original_name,
            content=content,
            collection_id=collection_uuid,
        )
        try:
            index_document(session, response.document_id)
        except DocumentIndexingError as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Document {response.document_id} was saved but indexing failed; retry with the reindex endpoint",
            ) from exc
        return response.model_copy(update={"status": ProcessingStatus.READY.value})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Could not save the processed document") from exc


@router.post("/web", response_model=DocumentIngestResponse, status_code=201)
def ingest_web_document(
    request: WebDocumentRequest,
    session: Session = Depends(get_db),
) -> DocumentIngestResponse:
    parser = WebParser()
    url = str(request.url)
    try:
        parsed = parser.fetch_and_parse(url)
        response = persist_parsed_document(
            session,
            parsed,
            filename=urlsplit(url).hostname or "web-page",
            content=parsed.text.encode("utf-8"),
            collection_id=request.collection_id,
            source_uri=url,
        )
        try:
            index_document(session, response.document_id)
        except DocumentIndexingError as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Document {response.document_id} was saved but indexing failed; retry with the reindex endpoint",
            ) from exc
        return response.model_copy(update={"status": ProcessingStatus.READY.value})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Could not ingest the requested web page") from exc


@router.post("/{document_id}/reindex", status_code=202)
def reindex_document(document_id: UUID, session: Session = Depends(get_db)) -> dict[str, str]:
    document = session.scalar(select(Document).where(Document.id == document_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    try:
        index_document(session, document_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DocumentIndexingError as exc:
        raise HTTPException(status_code=503, detail="Document could not be indexed; check service configuration and retry") from exc
    return {"document_id": str(document_id), "status": ProcessingStatus.READY.value}
