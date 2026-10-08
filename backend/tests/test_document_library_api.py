from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.api import documents as documents_api
from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.models.document import Document, DocumentChunk
from app.models.enums import ProcessingStatus


@pytest.mark.anyio
async def test_document_library_exposes_metadata_pdf_and_extracted_text(
    db_session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(upload_storage_dir=tmp_path)
    monkeypatch.setattr(documents_api, "get_settings", lambda: settings)
    document_id = uuid4()
    folder = tmp_path / str(document_id)
    folder.mkdir()
    pdf_path = folder / "paper.pdf"
    text_path = folder / "extracted.txt"
    pdf_path.write_bytes(b"%PDF-fixture")
    text_path.write_text("Evidence passage from the paper.", encoding="utf-8")
    db_session.add_all([
        Document(
            id=document_id, filename="paper.pdf", title="A Paper", source_type="pdf", storage_uri=str(pdf_path),
            metadata_json={"extracted_text_uri": str(text_path)}, status=ProcessingStatus.READY,
        ),
        DocumentChunk(document_id=document_id, chunk_index=0, text="Evidence passage.", source_type="pdf", metadata_json={}),
    ])
    db_session.commit()

    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            listed = await client.get("/api/documents")
            detail = await client.get(f"/api/documents/{document_id}")
            pdf = await client.get(f"/api/documents/{document_id}/file")
            extracted = await client.get(f"/api/documents/{document_id}/text")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert listed.status_code == detail.status_code == 200
    assert listed.json()[0]["chunk_count"] == 1
    assert detail.json()["title"] == "A Paper"
    assert pdf.content == b"%PDF-fixture"
    assert "X-Frame-Options" not in pdf.headers
    assert "http://localhost:3000" in pdf.headers["content-security-policy"]
    assert extracted.text == "Evidence passage from the paper."
