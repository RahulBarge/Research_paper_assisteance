from uuid import uuid4

from app.citations import CitationVerifier
from app.services.rag import INSUFFICIENT_EVIDENCE


def test_verifier_keeps_supported_cited_claims_and_drops_unsupported_claims() -> None:
    sources = [
        {
            "source_number": 1,
            "chunk_id": uuid4(),
            "document_id": uuid4(),
            "text": "The model achieved 91% accuracy on the test set.",
        },
        {"source_number": 2, "chunk_id": uuid4(), "document_id": uuid4(), "text": "The authors used five datasets."},
    ]
    answer = "The model achieved 91% accuracy [SOURCE 1]. The study enrolled 2,000 people."

    result = CitationVerifier().verify(answer, sources)

    assert result.answer == "The model achieved 91% accuracy [SOURCE 1]."
    assert result.citation_numbers == [1]
    assert len(result.sources) == 1
    assert result.removed_claim_count == 1


def test_verifier_removes_invalid_source_markers_and_returns_uncertainty() -> None:
    result = CitationVerifier().verify(
        "The result was 42% [SOURCE 99].",
        [{"source_number": 1, "text": "No matching evidence exists."}],
    )

    assert result.answer == INSUFFICIENT_EVIDENCE
    assert result.sources == []
    assert result.citation_numbers == []
    assert result.removed_claim_count == 1
