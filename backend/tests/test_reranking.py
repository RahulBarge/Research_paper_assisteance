from uuid import uuid4

from app.reranking.cross_encoder import CrossEncoderReranker
from app.retrieval.models import RetrievedChunk


def _candidate(text: str) -> RetrievedChunk:
    return RetrievedChunk(uuid4(), uuid4(), 0.5, text)


def test_cross_encoder_reranks_relevant_evidence_first_and_reduces_to_top_k() -> None:
    irrelevant = _candidate("The introduction describes the motivation.")
    relevant = _candidate("The experiment achieved 91% accuracy on the test set.")

    class FakeCrossEncoder:
        def predict(self, pairs, **_kwargs):
            assert pairs[0][1] == irrelevant.text
            assert pairs[1][1] == relevant.text
            return [0.1, 0.9]

    results = CrossEncoderReranker(model=FakeCrossEncoder()).rerank(
        "What was test accuracy?", [irrelevant, relevant], top_k=1
    )

    assert len(results) == 1
    assert results[0].chunk_id == relevant.chunk_id
    assert results[0].score == 0.9


def test_cross_encoder_failure_falls_back_to_hybrid_order() -> None:
    first, second = _candidate("first"), _candidate("second")

    class BrokenCrossEncoder:
        def predict(self, *_args, **_kwargs):
            raise RuntimeError("model unavailable")

    results = CrossEncoderReranker(model=BrokenCrossEncoder()).rerank("query", [first, second], top_k=2)

    assert results == [first, second]
