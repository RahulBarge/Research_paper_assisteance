import pytest
from httpx import ASGITransport, AsyncClient

from app.core import rate_limit
from app.core.config import Settings
from app.main import app


@pytest.mark.anyio
async def test_rate_limit_returns_429_when_counter_exceeds_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(rate_limit_enabled=True, rate_limit_requests=1, rate_limit_window_seconds=60)
    monkeypatch.setattr(rate_limit, "get_settings", lambda: settings)

    class Deny:
        def allow_request(self, *_args, **_kwargs):
            return False

    monkeypatch.setattr(rate_limit, "RedisCacheService", Deny)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/not-a-route")

    assert response.status_code == 429
    assert response.json()["detail"] == "Rate limit exceeded; retry later"
