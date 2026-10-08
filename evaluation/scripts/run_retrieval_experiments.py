"""Run vector, hybrid, and reranked retrieval against the golden corpus.

Requires the configured Gemini API and Qdrant/PostgreSQL services.
"""

import json
import sys
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.core.database import get_session_factory  # noqa: E402
from app.chunking import Chunk  # noqa: E402
from app.evaluation.metrics import metrics_dict, ranking_metrics  # noqa: E402
from app.embeddings import EmbeddingService  # noqa: E402
from app.models.document import Document, DocumentChunk, DocumentCollection  # noqa: E402
from app.models.enums import ProcessingStatus  # noqa: E402
from app.reranking.cross_encoder import CrossEncoderReranker  # noqa: E402
from app.retrieval.hybrid import HybridRetriever  # noqa: E402
from app.retrieval.qdrant import QdrantVectorStore  # noqa: E402
from app.retrieval.vector import VectorRetriever  # noqa: E402
from app.retrieval.bm25 import BM25Retriever  # noqa: E402
from app.retrieval.models import RetrievalFilters  # noqa: E402


def main() -> None:
    dataset_path = ROOT / "evaluation" / "datasets" / "golden_research.json"
    result_path = ROOT / "evaluation" / "results" / "retrieval_experiments.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    settings = get_settings()
    if not settings.gemini_api_key or not settings.gemini_api_key.get_secret_value():
        raise SystemExit("Set GEMINI_API_KEY before running live retrieval experiments.")
    session = get_session_factory()()
    store = QdrantVectorStore()
    try:
        embeddings = EmbeddingService()
        collection_id = uuid5(NAMESPACE_URL, "researchgpt-eval-collection:" + dataset["version"])
        collection = session.get(DocumentCollection, collection_id)
        if collection is None:
            session.add(DocumentCollection(id=collection_id, name=f"Evaluation fixture {dataset['version']}"))
        document_ids = {item["id"]: uuid5(NAMESPACE_URL, "researchgpt-eval:" + item["id"]) for item in dataset["documents"]}
        chunks = []
        persisted_chunks = []
        for doc in dataset["documents"]:
            doc_id = document_ids[doc["id"]]
            document = session.get(Document, doc_id)
            if document is None:
                document = Document(
                    id=doc_id, collection_id=collection_id, filename=f"{doc['document']}.txt", title=doc["document"], source_type="text",
                    status=ProcessingStatus.READY, metadata_json={"evaluation_fixture": True},
                )
                session.add(document)
            else:
                document.collection_id = collection_id
                document.status = ProcessingStatus.READY
            chunk_id = uuid5(NAMESPACE_URL, "researchgpt-eval-chunk:" + doc["id"])
            chunk = session.get(DocumentChunk, chunk_id)
            if chunk is None:
                chunk = DocumentChunk(
                    id=chunk_id, document_id=doc_id, chunk_index=0, text=doc["text"], source_type="text",
                    metadata_json={"evaluation_fixture": True},
                )
                session.add(chunk)
            else:
                chunk.text = doc["text"]
                chunk.metadata_json = {"document_name": doc["document"], "collection_id": str(collection_id), "evaluation_fixture": True}
            chunks.append((chunk_id, doc_id, doc["text"], {"document_name": doc["document"], "collection_id": str(collection_id), "evaluation_fixture": True}))
            persisted_chunks.append(Chunk(
                id=chunk_id, document_id=doc_id, chunk_index=0, text=doc["text"], page_number=None,
                section=None, subsection=None, source_type="text",
                metadata={"document_name": doc["document"], "collection_id": str(collection_id), "evaluation_fixture": True}, token_count=len(doc["text"].split()),
            ))
        session.commit()
        vectors = embeddings.embed_documents([item[2] for item in chunks])
        store.upsert_chunks(persisted_chunks, vectors)
        vector = VectorRetriever(embeddings, store)
        bm25 = BM25Retriever(session)
        hybrid = HybridRetriever(session, vector_retriever=vector, bm25_retriever=bm25)
        reranker = CrossEncoderReranker()
        pipelines = {
            "vector": lambda q, filters=None: vector.retrieve(q, filters=filters, top_k=6),
            "hybrid": lambda q, filters=None: hybrid.retrieve(q, filters=filters, top_k=24),
            "hybrid_reranked": lambda q, filters=None: reranker.rerank(q, hybrid.retrieve(q, filters=filters, top_k=24), top_k=6),
        }
        filters = RetrievalFilters(collection_id=collection_id)
        output = {
            "dataset_version": dataset["version"],
            "configuration": {
                "embedding_model": settings.gemini_embedding_model,
                "chunk_size": settings.chunk_size,
                "chunk_overlap": settings.chunk_overlap,
                "vector_top_k": settings.vector_top_k,
                "bm25_top_k": settings.bm25_top_k,
                "bm25_k1": settings.bm25_k1,
                "bm25_b": settings.bm25_b,
                "hybrid_top_k": settings.hybrid_top_k,
                "hybrid_vector_weight": settings.hybrid_vector_weight,
                "reranker_model": settings.reranker_model,
                "reranker_top_k": settings.rerank_top_k,
                "prompt_version": settings.prompt_version,
                "generation_model": settings.gemini_generation_model,
            },
            "pipelines": {},
        }
        for name, retrieve in pipelines.items():
            rankings, relevant = [], []
            for sample in dataset["samples"]:
                ranking = retrieve(sample["question"], filters=filters)
                rankings.append([str(item.chunk_id) for item in ranking])
                relevant.append({str(uuid5(NAMESPACE_URL, "researchgpt-eval-chunk:" + key)) for key in sample["relevant_chunk_ids"]})
            output["pipelines"][name] = metrics_dict(ranking_metrics(rankings, relevant, k=6))
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(output, indent=2))
    finally:
        session.close()


if __name__ == "__main__":
    main()
