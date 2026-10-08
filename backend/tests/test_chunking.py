from uuid import uuid4

from app.chunking import chunk_document
from app.ingestion.parsers.base import ParsedDocument, ParsedSection


def test_chunker_respects_configured_token_bounds_and_overlap() -> None:
    parsed = ParsedDocument(
        title="Methods",
        source_type="markdown",
        source_uri=None,
        sections=[ParsedSection("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu")],
    )
    chunks = chunk_document(parsed, uuid4(), document_name="methods.md", chunk_size=5, chunk_overlap=2)

    assert len(chunks) == 4
    assert all(chunk.token_count <= 5 for chunk in chunks)
    assert chunks[0].text.split()[-2:] == chunks[1].text.split()[:2]


def test_chunker_preserves_paragraph_structure_metadata_and_stable_ids() -> None:
    document_id = uuid4()
    parsed = ParsedDocument(
        title="Paper",
        source_type="pdf",
        source_uri=None,
        sections=[ParsedSection("First paragraph has several words.\n\nSecond paragraph has more words.", 4, "Results")],
    )

    chunks = chunk_document(parsed, document_id, document_name="paper.pdf", chunk_size=8, chunk_overlap=2)
    again = chunk_document(parsed, document_id, document_name="paper.pdf", chunk_size=10, chunk_overlap=2)

    assert len(chunks) == 2
    assert chunks[0].text.endswith("words.")
    assert chunks[0].id == again[0].id
    assert chunks[0].metadata["document_id"] == str(document_id)
    assert chunks[0].metadata["page"] == 4
    assert chunks[0].metadata["section"] == "Results"


def test_chunker_rejects_invalid_overlap() -> None:
    parsed = ParsedDocument("Title", "txt", None, [ParsedSection("text")])
    try:
        chunk_document(parsed, uuid4(), document_name="notes.txt", chunk_size=5, chunk_overlap=5)
    except ValueError as error:
        assert "overlap" in str(error)
    else:
        raise AssertionError("invalid overlap should be rejected")
