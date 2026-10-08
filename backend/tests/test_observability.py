import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.anyio
async def test_request_id_cors_and_security_headers_are_returned():
    request_id = "8428956b-6af9-4cc8-aa5a-7b736cedad82"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/health", headers={"X-Request-ID": request_id, "Origin": "http://localhost:3000"})

    assert response.status_code == 200
    assert response.headers["x-request-id"] == request_id
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
