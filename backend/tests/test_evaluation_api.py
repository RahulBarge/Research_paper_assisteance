import pytest
from httpx import ASGITransport, AsyncClient

from app.api import evaluation as evaluation_api
from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.models.evaluation import EvaluationRun


@pytest.mark.anyio
async def test_ragas_evaluation_api_persists_metrics_and_applies_thresholds(db_session, monkeypatch: pytest.MonkeyPatch):
    settings = Settings(
        ragas_faithfulness_threshold=0.8, ragas_answer_relevance_threshold=0.7,
        ragas_context_relevance_threshold=0.7, ragas_context_recall_threshold=0.7,
    )
    monkeypatch.setattr(evaluation_api, "get_settings", lambda: settings)
    monkeypatch.setattr(evaluation_api, "evaluate_with_ragas", lambda _samples: {
        "faithfulness": 0.9, "answer_relevancy": 0.82, "context_relevance": 0.8, "context_recall": 0.78,
    })

    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/evaluation/run", json={
                "name": "Release evaluation", "samples": [{
                    "question": "What did the study find?", "answer": "It found a change.",
                    "contexts": ["The study found a change."], "reference": "The study found a change.",
                }],
            })
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 201
    body = response.json()
    assert body["passed"] is True
    assert body["metrics"]["context_recall"] == 0.78
    saved = db_session.query(EvaluationRun).one()
    assert saved.status == "PASSED"
    assert saved.config_json["sample_count"] == 1
