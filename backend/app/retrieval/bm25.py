"""BM25 lexical retrieval over persisted document chunks."""

import re
import logging
from time import perf_counter

from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.document import Document, DocumentChunk
from app.models.enums import ProcessingStatus
from app.retrieval.models import RetrievalFilters, RetrievedChunk
from collections import Counter

TOKEN_PATTERN = re.compile(r"[\w]+(?:[-_.][\w]+)*", re.UNICODE)
logger = logging.getLogger(__name__)


def tokenize(text: str) -> list[str]:
    """Preserve identifiers, model names, abbreviations, and numeric values."""
    return [term.casefold() for term in TOKEN_PATTERN.findall(text)]


class BM25Retriever:
    def __init__(self, session: Session) -> None:
        self.session = session

    def retrieve(
        self,
        query: str,
        *,
        filters: RetrievalFilters | None = None,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        started = perf_counter()
        terms = tokenize(query)
        if not terms:
            return []
        settings = get_settings()
        statement = (
            select(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(Document.status == ProcessingStatus.READY)
            .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        )
        if filters:
            if filters.document_id:
                statement = statement.where(Document.id == filters.document_id)
            if filters.collection_id:
                statement = statement.where(Document.collection_id == filters.collection_id)
            if filters.source_type:
                statement = statement.where(DocumentChunk.source_type == filters.source_type)
            if filters.page is not None:
                statement = statement.where(DocumentChunk.page_number == filters.page)
        rows = list(self.session.execute(statement).all())
        if not rows:
            return []
        corpus = [tokenize(chunk.text) for chunk, _ in rows]
        if not any(corpus):
            return []
        scores = BM25Okapi(corpus, k1=settings.bm25_k1, b=settings.bm25_b).get_scores(terms)
        # BM25's IDF is exactly zero for every term in a one-document corpus.
        # Preserve useful filtered retrieval with a simple term-frequency score.
        if len(rows) == 1 or max((float(score) for score in scores), default=0.0) <= 0:
            query_terms = Counter(terms)
            corpus_counts = [Counter(doc) for doc in corpus]
            scores = [
                sum(min(query_terms[token], counts.get(token, 0)) for token in query_terms)
                for counts in corpus_counts
            ]
        limit = top_k or settings.bm25_top_k
        ranked = sorted(enumerate(scores), key=lambda item: float(item[1]), reverse=True)
        results: list[RetrievedChunk] = []
        for index, score in ranked:
            value = float(score)
            if value <= 0:
                continue
            chunk, document = rows[index]
            metadata = {
                **chunk.metadata_json,
                "document_name": document.filename,
                "title": document.title,
                "collection_id": str(document.collection_id) if document.collection_id else None,
            }
            results.append(
                RetrievedChunk(
                    chunk_id=chunk.id,
                    document_id=chunk.document_id,
                    score=value,
                    text=chunk.text,
                    page=chunk.page_number,
                    section=chunk.section,
                    metadata=metadata,
                )
            )
            if len(results) >= limit:
                break
        logger.info("BM25 retrieval completed", extra={"stage": "bm25", "latency_ms": round((perf_counter() - started) * 1000, 2)})
        return results
