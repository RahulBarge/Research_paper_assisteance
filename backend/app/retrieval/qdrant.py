"""Qdrant collection lifecycle, indexing, deletion, and filtered search."""

from uuid import UUID

from qdrant_client import QdrantClient, models

from app.chunking import Chunk
from app.core.clients import get_qdrant_client
from app.core.config import get_settings
from app.retrieval.models import RetrievalFilters, RetrievedChunk


class QdrantVectorStore:
    def __init__(self, client: QdrantClient | None = None) -> None:
        self.settings = get_settings()
        self.client = client or get_qdrant_client()

    @property
    def collection_name(self) -> str:
        return self.settings.qdrant_collection_name

    def ensure_collection(self) -> None:
        existing = {item.name for item in self.client.get_collections().collections}
        if self.collection_name in existing:
            return
        self.client.create_collection(
            collection_name=self.collection_name,
            vectors_config=models.VectorParams(
                size=self.settings.embedding_dimensions,
                distance=models.Distance.COSINE,
            ),
        )
        for field in ("document_id", "collection_id", "source_type", "page"):
            schema = models.PayloadSchemaType.INTEGER if field == "page" else models.PayloadSchemaType.KEYWORD
            self.client.create_payload_index(
                collection_name=self.collection_name,
                field_name=field,
                field_schema=schema,
                wait=True,
            )

    def upsert_chunks(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("Each chunk must have exactly one embedding")
        if not chunks:
            return
        self.ensure_collection()
        points = [
            models.PointStruct(
                id=str(chunk.id),
                vector=vector,
                payload={
                    "chunk_id": str(chunk.id),
                    "document_id": str(chunk.document_id),
                    "text": chunk.text,
                    "page": chunk.page_number,
                    "section": chunk.section,
                    "subsection": chunk.subsection,
                    "source_type": chunk.source_type,
                    **chunk.metadata,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        self.client.upsert(collection_name=self.collection_name, points=points, wait=True)

    def delete_document(self, document_id: UUID) -> None:
        if not self.client.collection_exists(self.collection_name):
            return
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[models.FieldCondition(key="document_id", match=models.MatchValue(value=str(document_id)))]
                )
            ),
            wait=True,
        )

    def delete_collection_documents(self, collection_id: UUID) -> None:
        if not self.client.collection_exists(self.collection_name):
            return
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[models.FieldCondition(key="collection_id", match=models.MatchValue(value=str(collection_id)))]
                )
            ),
            wait=True,
        )

    def search(
        self,
        vector: list[float],
        *,
        filters: RetrievalFilters | None = None,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        if not self.client.collection_exists(self.collection_name):
            return []
        must: list[models.FieldCondition] = []
        if filters:
            if filters.document_id:
                must.append(models.FieldCondition(key="document_id", match=models.MatchValue(value=str(filters.document_id))))
            if filters.collection_id:
                must.append(models.FieldCondition(key="collection_id", match=models.MatchValue(value=str(filters.collection_id))))
            if filters.source_type:
                must.append(models.FieldCondition(key="source_type", match=models.MatchValue(value=filters.source_type)))
            if filters.page is not None:
                must.append(models.FieldCondition(key="page", match=models.MatchValue(value=filters.page)))
        result = self.client.query_points(
            collection_name=self.collection_name,
            query=vector,
            query_filter=models.Filter(must=must) if must else None,
            limit=top_k or self.settings.vector_top_k,
            with_payload=True,
        )
        found: list[RetrievedChunk] = []
        for point in result.points:
            payload = point.payload or {}
            try:
                found.append(
                    RetrievedChunk(
                        chunk_id=UUID(str(payload["chunk_id"])),
                        document_id=UUID(str(payload["document_id"])),
                        score=float(point.score),
                        text=str(payload.get("text", "")),
                        page=payload.get("page"),
                        section=payload.get("section"),
                        metadata=payload,
                    )
                )
            except (KeyError, ValueError):
                continue
        return found
