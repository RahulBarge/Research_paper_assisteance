import pytest
from httpx import ASGITransport, AsyncClient

from app.api import health as health_api
from app.main import app


@pytest.mark.anyio
async def test_readiness_returns_200_when_every_dependency_is_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health_api, "_database_ready", lambda: True)
    monkeypatch.setattr(health_api, "_redis_ready", lambda: True)
    monkeypatch.setattr(health_api, "_qdrant_ready", lambda: True)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "components": {"postgresql": "ok", "redis": "ok", "qdrant": "ok"},
    }


@pytest.mark.anyio
async def test_readiness_returns_503_without_exposing_exception_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(health_api, "_database_ready", lambda: True)
    monkeypatch.setattr(health_api, "_redis_ready", lambda: (_ for _ in ()).throw(RuntimeError("private host")))
    monkeypatch.setattr(health_api, "_qdrant_ready", lambda: True)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "components": {"postgresql": "ok", "redis": "unavailable", "qdrant": "ok"},
    }
    assert "private host" not in response.text
