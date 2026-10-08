from uuid import uuid4

import pytest
from qdrant_client import QdrantClient

from app.chunking import Chunk
from app.core.config import Settings
from app.retrieval.models import RetrievalFilters
from app.retrieval.qdrant import QdrantVectorStore


def test_qdrant_vector_store_indexes_and_filters_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.retrieval import qdrant

    monkeypatch.setattr(qdrant, "get_settings", lambda: Settings(embedding_dimensions=3, qdrant_collection_name="unit_chunks"))
    client = QdrantClient(":memory:")
    store = QdrantVectorStore(client=client)
    document_id, collection_id = uuid4(), uuid4()
    chunk = Chunk(
        id=uuid4(),
        document_id=document_id,
        chunk_index=0,
        text="The method achieved 91% accuracy.",
        page_number=3,
        section="Results",
        subsection=None,
        source_type="pdf",
        metadata={"document_id": str(document_id), "collection_id": str(collection_id), "source_type": "pdf"},
        token_count=7,
    )

    store.upsert_chunks([chunk], [[0.1, 0.2, 0.3]])
    results = store.search(
        [0.1, 0.2, 0.3],
        filters=RetrievalFilters(collection_id=collection_id, page=3),
        top_k=5,
    )
    excluded = store.search([0.1, 0.2, 0.3], filters=RetrievalFilters(document_id=uuid4()), top_k=5)

    assert len(results) == 1
    assert results[0].chunk_id == chunk.id
    assert results[0].document_id == document_id
    assert results[0].page == 3
    assert results[0].text == chunk.text
    assert excluded == []
    client.close()
