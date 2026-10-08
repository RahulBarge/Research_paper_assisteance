from uuid import uuid4

from app.models.document import Document, DocumentChunk
from app.models.enums import ProcessingStatus
from app.retrieval.bm25 import BM25Retriever
from app.retrieval.models import RetrievalFilters


def test_bm25_finds_rare_technical_terms_and_respects_filters(db_session) -> None:
    collection_id = uuid4()
    target_id, other_id, decoy_id = uuid4(), uuid4(), uuid4()
    documents = [
        Document(id=target_id, collection_id=collection_id, filename="gemini.pdf", source_type="pdf", status=ProcessingStatus.READY),
        Document(id=other_id, filename="methods.md", source_type="markdown", status=ProcessingStatus.READY),
        Document(id=decoy_id, filename="background.txt", source_type="txt", status=ProcessingStatus.READY),
    ]
    chunks = [
        DocumentChunk(
            id=uuid4(), document_id=target_id, chunk_index=0,
            text="Gemini-embedding-2 uses a 768-dimensional vector.", source_type="pdf", page_number=5,
            section="Model", metadata_json={},
        ),
        DocumentChunk(
            id=uuid4(), document_id=other_id, chunk_index=0,
            text="BM25 ranks exact tokens, model names, and numeric values.", source_type="markdown", metadata_json={},
        ),
        DocumentChunk(
            id=uuid4(), document_id=decoy_id, chunk_index=0,
            text="This background source discusses semantic indexing.", source_type="txt", metadata_json={},
        ),
        DocumentChunk(
            id=uuid4(), document_id=uuid4(), chunk_index=0,
            text="A failed document mentions Gemini-embedding-2.", source_type="txt", metadata_json={},
        ),
    ]
    failed_doc_id = chunks[-1].document_id
    documents.append(
        Document(id=failed_doc_id, filename="failed.txt", source_type="txt", status=ProcessingStatus.FAILED)
    )
    db_session.add_all([*documents, *chunks])
    db_session.commit()

    retriever = BM25Retriever(db_session)
    results = retriever.retrieve(
        "Gemini-embedding-2 768",
        filters=RetrievalFilters(collection_id=collection_id, source_type="pdf"),
        top_k=5,
    )

    assert len(results) == 1
    assert results[0].document_id == target_id
    assert results[0].page == 5
    assert results[0].metadata["document_name"] == "gemini.pdf"


def test_bm25_returns_empty_for_nonmatching_terms(db_session) -> None:
    assert BM25Retriever(db_session).retrieve("no-such-term") == []
