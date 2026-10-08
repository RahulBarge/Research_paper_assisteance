from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.api import questions as questions_api
from app.core.database import get_db
from app.main import app


@pytest.mark.anyio
async def test_question_endpoint_returns_sources_and_filters(db_session, monkeypatch: pytest.MonkeyPatch) -> None:
    document_id, collection_id = uuid4(), uuid4()

    class FakeRAGService:
        def ask(self, question, *, filters, top_k, session):
            assert question == "What is the result?"
            assert filters.document_id == document_id
            assert filters.collection_id == collection_id
            assert top_k == 3
            assert session is db_session
            return {"answer": "The result was 91% [SOURCE 1].", "sources": [], "retrieval_count": 0}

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
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert response.json()["answer"] == "The result was 91% [SOURCE 1]."
