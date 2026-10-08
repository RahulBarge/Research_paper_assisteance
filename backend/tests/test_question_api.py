from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.api import questions as questions_api
from app.core.database import get_db
from app.main import app
from app.models.conversation import Citation, Message
from app.models.document import Document, DocumentChunk, DocumentCollection
from app.models.enums import ProcessingStatus
from app.schemas.questions import AnswerResponse, SourceResponse
from app.schemas.questions import AnswerResponse
from sqlalchemy import select


@pytest.mark.anyio
async def test_question_endpoint_returns_sources_and_filters(db_session, monkeypatch: pytest.MonkeyPatch) -> None:
    document_id, collection_id, chunk_id = uuid4(), uuid4(), uuid4()
    db_session.add(DocumentCollection(id=collection_id, name="Research collection"))
    db_session.add(
        Document(
            id=document_id,
            collection_id=collection_id,
            filename="paper.pdf",
            title="Research paper",
            source_type="pdf",
            status=ProcessingStatus.READY,
            metadata_json={},
        )
    )
    db_session.add(
        DocumentChunk(
            id=chunk_id,
            document_id=document_id,
            chunk_index=0,
            text="The result was 91% accuracy.",
            page_number=6,
            section="Results",
            source_type="pdf",
            metadata_json={},
        )
    )
    db_session.commit()

    class FakeRAGService:
        calls = []

        def ask(self, question, *, filters, top_k, session, history, language):
            self.calls.append(history)
            assert session is db_session
            assert language is None
            if not history:
                assert question == "What is the result?"
                assert filters.document_id == document_id
                assert filters.collection_id == collection_id
                assert top_k == 3
            else:
                assert filters.collection_id == collection_id
                assert history[0]["content"] == "What is the result?"
            return AnswerResponse(
                answer="The result was 91% [SOURCE 1].",
                sources=[
                    SourceResponse(
                        source_number=1,
                        chunk_id=chunk_id,
                        document_id=document_id,
                        document_name="paper.pdf",
                        page=6,
                        section="Results",
                        text="The result was 91% accuracy.",
                        score=0.9,
                        metadata={},
                    )
                ],
                retrieval_count=1,
            )

    monkeypatch.setattr(questions_api, "RAGService", FakeRAGService)

    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/qa/ask",
                json={
                    "question": " What is the result? ",
                    "document_id": str(document_id),
                    "collection_id": str(collection_id),
                    "top_k": 3,
                },
            )
            conversation_id = response.json()["conversation_id"]
            follow_up = await client.post(
                "/api/qa/ask",
                json={"question": "What did it measure?", "conversation_id": conversation_id},
            )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert response.json()["answer"] == "The result was 91% [SOURCE 1]."
    assert follow_up.status_code == 200
    assert len(FakeRAGService.calls) == 2
    assert len(db_session.scalars(select(Message)).all()) == 4
    assert db_session.scalar(select(Citation).where(Citation.chunk_id == chunk_id)) is not None
