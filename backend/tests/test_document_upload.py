from pathlib import Path
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api import documents as documents_api
from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.models.document import Document, ProcessingJob
from app.services.document_ingestion import DocumentIndexingError, index_document


@pytest.mark.anyio
async def test_upload_persists_original_parsed_text_and_processing_state(
    db_session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(upload_storage_dir=tmp_path)
    monkeypatch.setattr(documents_api, "get_settings", lambda: settings)
    monkeypatch.setattr("app.services.document_ingestion.get_settings", lambda: settings)

    class FakeEmbeddings:
        def __init__(self):
            pass

        def embed_documents(self, texts, *, title=None):
            return [[0.1] * settings.embedding_dimensions for _ in texts]

    class FakeVectorStore:
        def upsert_chunks(self, chunks, vectors):
            assert len(chunks) == len(vectors)

    monkeypatch.setattr("app.embeddings.EmbeddingService", FakeEmbeddings)
    monkeypatch.setattr("app.retrieval.qdrant.QdrantVectorStore", FakeVectorStore)

    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/documents/upload",
                files={"file": ("notes.txt", b"A research result.", "text/plain")},
            )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 201
    body = response.json()
    document = db_session.scalar(select(Document).where(Document.id == UUID(body["document_id"])))
    job = db_session.scalar(select(ProcessingJob).where(ProcessingJob.id == UUID(body["processing_job_id"])))
    assert document is not None and document.status == "READY"
    assert Path(document.storage_uri).read_bytes() == b"A research result."
    assert Path(document.metadata_json["extracted_text_uri"]).read_text(encoding="utf-8") == "A research result."
    assert job is not None and job.stage == "ready"
    assert job.status == "SUCCEEDED"
    assert body["chunk_count"] == 1


@pytest.mark.anyio
async def test_upload_rejects_unsupported_file_type() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/documents/upload",
            files={"file": ("payload.exe", b"not a document", "application/octet-stream")},
        )

    assert response.status_code == 415


def test_index_failure_marks_document_and_job_failed_without_leaking_service_error(db_session) -> None:
    from uuid import uuid4

    from app.models.document import DocumentChunk

    document_id = uuid4()
    db_session.add_all(
        [
            Document(
                id=document_id,
                filename="paper.txt",
                source_type="txt",
                status="PROCESSING",
                metadata_json={},
            ),
            DocumentChunk(
                id=uuid4(),
                document_id=document_id,
                chunk_index=0,
                text="Evidence chunk.",
                source_type="txt",
                metadata_json={},
            ),
            ProcessingJob(document_id=document_id, status="RUNNING", stage="chunking"),
        ]
    )
    db_session.commit()

    class BrokenEmbeddings:
        def embed_documents(self, *_args, **_kwargs):
            raise RuntimeError("private endpoint and credentials")

    with pytest.raises(DocumentIndexingError, match="could not be indexed"):
        index_document(db_session, document_id, embeddings=BrokenEmbeddings(), store=object())

    document = db_session.get(Document, document_id)
    job = db_session.query(ProcessingJob).filter_by(document_id=document_id).one()
    assert document.status == "FAILED"
    assert document.error_message == "Embedding or vector indexing failed"
    assert "private endpoint" not in document.error_message
    assert job.status == "FAILED"
