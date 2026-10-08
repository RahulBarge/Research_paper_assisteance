from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.generation.gemini import GenerationService
from app.retrieval.models import RetrievedChunk
from app.retrieval.hybrid import HybridRetriever
from app.services.rag import INSUFFICIENT_EVIDENCE, RAGService


class FakeGenerationClient:
    def __init__(self) -> None:
        self.request = None

    def generate_content(self, *, model: str, contents: str, config):
        self.request = {"model": model, "contents": contents, "config": config}
        return SimpleNamespace(text="Accuracy was 91% [SOURCE 1].")


class FakeRetriever:
    def __init__(self, chunks):
        self.chunks = chunks
        self.request = None

    def retrieve(self, query, *, filters=None, top_k=None):
        self.request = {"query": query, "filters": filters, "top_k": top_k}
        return self.chunks


def test_generation_service_uses_versioned_grounded_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.generation import gemini

    settings = Settings(gemini_generation_model="gemini-3.8-flash", prompt_version="v1")
    monkeypatch.setattr(gemini, "get_settings", lambda: settings)
    client = FakeGenerationClient()

    answer, latency = GenerationService(client=client).generate(
        "What was accuracy?", "[SOURCE 1]\nDocument: paper.pdf\nTEXT:\nAccuracy was 91%."
    )

    assert "91%" in answer
    assert latency >= 0
    assert "What was accuracy?" in client.request["contents"]
    assert "Accuracy was 91%" in client.request["contents"]
    assert client.request["model"] == "gemini-3.8-flash"


def test_generation_service_streams_model_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.generation import gemini

    settings = Settings(prompt_version="v1")
    monkeypatch.setattr(gemini, "get_settings", lambda: settings)

    class StreamClient:
        def generate_content_stream(self, **_kwargs):
            yield SimpleNamespace(text="First verified sentence. ")
            yield SimpleNamespace(text="Second sentence.")

    emitted = []
    answer, latency = GenerationService(client=StreamClient()).generate_stream(
        "Question?", "Evidence.", on_chunk=emitted.append
    )
    assert answer == "First verified sentence. Second sentence."
    assert emitted == ["First verified sentence. ", "Second sentence."]
    assert latency >= 0


def test_rag_returns_uncertainty_without_calling_generation_when_no_evidence() -> None:
    class NeverGenerate:
        def generate(self, *_args, **_kwargs):
            raise AssertionError("generation must not run without evidence")

    response = RAGService(retriever=FakeRetriever([]), generation=NeverGenerate()).ask("Question?")

    assert response.answer == INSUFFICIENT_EVIDENCE
    assert response.sources == []
    assert response.retrieval_count == 0


def test_rag_passes_evidence_and_preserves_source_metadata() -> None:
    document_id, chunk_id = uuid4(), uuid4()
    chunk = RetrievedChunk(
        chunk_id=chunk_id,
        document_id=document_id,
        score=0.84,
        text="Accuracy was 91%.",
        page=6,
        section="Results",
        metadata={"document_name": "paper.pdf"},
    )
    retriever = FakeRetriever([chunk])

    class FakeGeneration:
        def generate(self, question, context, **_kwargs):
            assert question == "What was accuracy?"
            assert "Page: 6" in context
            return "Accuracy was 91% [SOURCE 1].", 0.01

    response = RAGService(retriever=retriever, generation=FakeGeneration()).ask("What was accuracy?", top_k=8)

    assert response.sources[0].document_id == document_id
    assert response.sources[0].chunk_id == chunk_id
    assert response.sources[0].page == 6
    assert response.retrieval_count == 1


def test_streaming_workflow_emits_only_verified_sentences() -> None:
    document_id, chunk_id = uuid4(), uuid4()
    chunk = RetrievedChunk(chunk_id, document_id, 0.9, "Accuracy was 91%.", page=2, metadata={"document_name": "paper.pdf"})
    events = []

    class StreamingGeneration:
        def generate_stream(self, _question, _context, *, on_chunk, **_kwargs):
            on_chunk("Accuracy was 91% [SOURCE 1]. Unsupported claim [SOURCE 9].")
            return "Accuracy was 91% [SOURCE 1]. Unsupported claim [SOURCE 9].", 0.01

    response = RAGService(retriever=FakeRetriever([chunk]), generation=StreamingGeneration()).ask(
        "What is the accuracy?", event_callback=lambda *event: events.append(event)
    )

    tokens = [value for kind, value in events if kind == "token"]
    assert tokens == ["Accuracy was 91% [SOURCE 1]. "]
    assert response.answer == "Accuracy was 91% [SOURCE 1]."


def test_hybrid_fusion_rewards_candidates_found_by_both_methods(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.retrieval import hybrid

    settings = Settings(hybrid_top_k=10, hybrid_vector_weight=0.5)
    monkeypatch.setattr(hybrid, "get_settings", lambda: settings)
    ids = [uuid4() for _ in range(4)]
    document_id = uuid4()

    def chunk(index, score):
        return RetrievedChunk(ids[index], document_id, score, f"chunk {index}")

    class FakeVector:
        def retrieve(self, *_args, **_kwargs):
            return [chunk(0, 0.9), chunk(1, 0.8), chunk(3, 0.7)]

    class FakeBM25:
        def retrieve(self, *_args, **_kwargs):
            return [chunk(1, 4.0), chunk(2, 2.0)]

    retriever = HybridRetriever(None, vector_retriever=FakeVector(), bm25_retriever=FakeBM25())
    results = retriever.retrieve("query", top_k=3)

    assert results[0].chunk_id == ids[1]
    assert results[0].score == pytest.approx(0.75)
    assert results[1].score == pytest.approx(0.5)
    assert len(results) == 3
