from pathlib import Path
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api import documents as documents_api, questions as questions_api
from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.models.conversation import Citation
from app.models.document import Document, DocumentChunk
from app.retrieval.models import RetrievedChunk
from app.services.rag import RAGService


@pytest.mark.anyio
async def test_upload_to_index_to_cited_answer_workflow(db_session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    settings = Settings(upload_storage_dir=tmp_path, embedding_dimensions=3, rate_limit_enabled=False)
    monkeypatch.setattr(documents_api, "get_settings", lambda: settings)
    monkeypatch.setattr("app.services.document_ingestion.get_settings", lambda: settings)
    monkeypatch.setattr(questions_api, "get_settings", lambda: settings)

    class FakeEmbeddings:
        def __init__(self): pass
        def embed_documents(self, texts, *, title=None): return [[0.1, 0.2, 0.3] for _ in texts]

    class FakeVectorStore:
        def upsert_chunks(self, chunks, vectors):
            assert len(chunks) == len(vectors) == 1
            self.indexed_ids = [chunk.id for chunk in chunks]

    fake_store = FakeVectorStore()
    monkeypatch.setattr("app.embeddings.EmbeddingService", FakeEmbeddings)
    monkeypatch.setattr("app.retrieval.qdrant.QdrantVectorStore", lambda: fake_store)

    class FakeRetriever:
        def retrieve(self, _query, *, filters=None, top_k=None):
            chunk = db_session.scalar(select(DocumentChunk))
            document = db_session.get(Document, chunk.document_id)
            return [RetrievedChunk(
                chunk_id=chunk.id, document_id=document.id, score=0.9, text=chunk.text,
                metadata={"document_name": document.filename},
            )]

    class PassThroughReranker:
        def rerank(self, _query, candidates, *, top_k=None): return candidates[:top_k]

    class FakeGeneration:
        def generate(self, _question, _context, **_kwargs): return "The paper reports 91% accuracy [SOURCE 1].", 0.01

    monkeypatch.setattr(questions_api, "RAGService", lambda: RAGService(
        retriever=FakeRetriever(), generation=FakeGeneration(), reranker=PassThroughReranker()
    ))

    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            upload = await client.post("/api/documents/upload", files={"file": (
                "paper.txt", b"The paper reports 91% accuracy on the held-out test set.", "text/plain"
            )})
            assert upload.status_code == 201
            document_id = UUID(upload.json()["document_id"])
            question = await client.post("/api/qa/ask", json={"question": "What accuracy did the paper report?", "document_id": str(document_id)})
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert upload.json()["status"] == "READY"
    assert fake_store.indexed_ids
    assert question.status_code == 200
    result = question.json()
    assert result["answer"] == "The paper reports 91% accuracy [SOURCE 1]."
    assert result["sources"][0]["document_id"] == str(document_id)
    assert result["sources"][0]["chunk_id"] == str(fake_store.indexed_ids[0])
    assert UUID(result["conversation_id"])
    assert db_session.query(Citation).count() == 1
