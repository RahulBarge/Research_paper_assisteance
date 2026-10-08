"""Document upload and web ingestion endpoints."""

from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.ingestion.parsers import get_parser
from app.ingestion.parsers.web import WebParser
from app.models.document import Document
from app.models.enums import ProcessingStatus
from app.schemas.documents import DocumentIngestResponse, WebDocumentRequest
from app.services.document_ingestion import DocumentIndexingError, index_document, persist_parsed_document

router = APIRouter(prefix="/documents", tags=["documents"])
SUPPORTED_TYPES = {"pdf", "md", "markdown", "txt"}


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
