import json
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.orm import sessionmaker

from app.api import questions as questions_api
from app.main import app
from app.models.conversation import Conversation
from app.schemas.questions import AnswerResponse


@pytest.mark.anyio
async def test_stream_endpoint_emits_stages_verified_text_and_persisted_final(
    db_engine, db_session, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    monkeypatch.setattr(questions_api, "get_session_factory", lambda: factory)

    class FakeRAG:
        def ask(self, _question, *, event_callback, **_kwargs):
            event_callback("stage", "searching")
            event_callback("token", "Evidence-backed sentence [SOURCE 1]. ")
            return AnswerResponse(answer="Evidence-backed sentence [SOURCE 1].", sources=[])

    monkeypatch.setattr(questions_api, "RAGService", FakeRAG)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/qa/stream", json={"question": "Summarize the evidence"})

    assert response.status_code == 200
    assert "event: stage" in response.text
    assert '"text": "Evidence-backed sentence [SOURCE 1]. "' in response.text
    final_line = next(line[6:] for line in response.text.splitlines() if line.startswith("data: {") and "conversation_id" in line)
    final = json.loads(final_line)
    assert final["answer"] == "Evidence-backed sentence [SOURCE 1]."
    assert UUID(final["conversation_id"])
    assert db_session.query(Conversation).count() == 1
