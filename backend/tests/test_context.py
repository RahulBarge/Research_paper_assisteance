from uuid import uuid4

from app.generation.context import ContextBuilder
from app.retrieval.models import RetrievedChunk


def _chunk(text: str, score: float) -> RetrievedChunk:
    return RetrievedChunk(uuid4(), uuid4(), score, text, metadata={"document_name": "paper.pdf"})


def test_context_builder_deduplicates_and_orders_by_relevance() -> None:
    low = _chunk("Lower ranked evidence has enough words to be useful.", 0.2)
    high = _chunk("Higher ranked evidence has enough words to be useful.", 0.9)
    duplicate = _chunk("  HIGHER   ranked evidence has enough words to be useful. ", 0.8)

    context, sources = ContextBuilder(max_tokens=100).build([low, duplicate, high])

    assert len(sources) == 2
    assert sources[0]["text"] == high.text
    assert "[SOURCE 1]" in context and "[SOURCE 2]" in context
    assert context.index(high.text) < context.index(low.text)


def test_context_builder_respects_token_limit_without_dropping_source_metadata() -> None:
    chunk = RetrievedChunk(
        uuid4(), uuid4(), 0.9, "alpha beta gamma delta epsilon zeta", page=7, section="Results", metadata={"document_name": "study.pdf"}
    )

    context, sources = ContextBuilder(max_tokens=3).build([chunk])

    assert sources[0]["text"] == "alpha beta gamma"
    assert "Page: 7" in context
    assert "Section: Results" in context
