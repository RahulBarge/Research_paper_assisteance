from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.embeddings.gemini import EmbeddingError, EmbeddingService


class FakeEmbeddingClient:
    def __init__(self, dimension: int) -> None:
        self.dimension = dimension
        self.calls: list[dict[str, object]] = []
        self.failures = 0

    def embed_content(self, *, model: str, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if self.failures:
            self.failures -= 1
            raise RuntimeError("transient")
        inputs = contents if isinstance(contents, list) else [contents]
        texts = [
            item.parts[0].text if hasattr(item, "parts") else item
            for item in inputs
        ]
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=[float(len(text) + index)] * self.dimension) for index, text in enumerate(texts)]
        )


def test_embedding_service_batches_documents_and_uses_retrieval_task_types(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.embeddings import gemini

    settings = Settings(embedding_dimensions=3, embedding_batch_size=2, gemini_embedding_model="gemini-embedding-2")
    monkeypatch.setattr(gemini, "get_settings", lambda: settings)
    client = FakeEmbeddingClient(3)

    class EmptyCache:
        def get_json(self, _key):
            return None

        def set_json(self, *_args):
            return True

    service = EmbeddingService(client=client, cache=EmptyCache())

    vectors = service.embed_documents(["one", "two", "three"], title="Paper")
    query = service.embed_query("What is the result?")

    assert len(vectors) == 3 and len(query) == 3
    assert len(client.calls) == 3
    content_batch = client.calls[0]["contents"]
    assert [item.parts[0].text for item in content_batch] == ["one", "two"]
    assert client.calls[0]["config"].task_type == "RETRIEVAL_DOCUMENT"
    assert client.calls[-1]["config"].task_type == "RETRIEVAL_QUERY"


def test_embedding_service_retries_transient_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.embeddings import gemini

    settings = Settings(embedding_dimensions=2, embedding_retries=1)
    monkeypatch.setattr(gemini, "get_settings", lambda: settings)
    monkeypatch.setattr(gemini.time, "sleep", lambda _: None)
    client = FakeEmbeddingClient(2)
    client.failures = 1

    vectors = EmbeddingService(client=client).embed_text("sample")

    assert len(vectors) == 2
    assert len(client.calls) == 2


def test_embedding_service_raises_a_safe_error_after_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.embeddings import gemini

    settings = Settings(embedding_dimensions=2, embedding_retries=0)
    monkeypatch.setattr(gemini, "get_settings", lambda: settings)
    client = FakeEmbeddingClient(2)
    client.failures = 1

    with pytest.raises(EmbeddingError, match="temporarily unavailable"):
        EmbeddingService(client=client).embed_query("query")
