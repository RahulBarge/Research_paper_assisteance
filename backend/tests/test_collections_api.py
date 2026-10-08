from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.api import collections as collections_api
from app.core.database import get_db
from app.main import app


@pytest.mark.anyio
async def test_collection_crud_and_document_membership(db_session, monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeVectorStore:
        def delete_collection_documents(self, _collection_id):
            pass

    monkeypatch.setattr(collections_api, "QdrantVectorStore", FakeVectorStore)

    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/api/collections", json={"name": "Transformer papers", "description": "Tests"})
            collection_id = created.json()["id"]
            listed = await client.get("/api/collections")
            detail = await client.get(f"/api/collections/{collection_id}")
            updated = await client.patch(f"/api/collections/{collection_id}", json={"name": "Transformers"})
            deleted = await client.delete(f"/api/collections/{collection_id}")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert created.status_code == 201
    assert UUID(collection_id)
    assert listed.json()[0]["name"] == "Transformer papers"
    assert detail.json()["documents"] == []
    assert updated.json()["name"] == "Transformers"
    assert deleted.status_code == 204
