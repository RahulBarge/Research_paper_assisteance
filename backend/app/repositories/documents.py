"""Repositories for document and collection metadata."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentCollection
from app.repositories.base import BaseRepository


class DocumentRepository(BaseRepository[Document]):
    def __init__(self) -> None:
        super().__init__(Document)

    def list_by_collection(
        self, session: Session, collection_id: UUID, *, limit: int = 100, offset: int = 0
    ) -> list[Document]:
        statement = (
            select(Document)
            .where(Document.collection_id == collection_id)
            .order_by(Document.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(session.scalars(statement).all())


class CollectionRepository(BaseRepository[DocumentCollection]):
    def __init__(self) -> None:
        super().__init__(DocumentCollection)

    def list_for_user(
        self, session: Session, user_id: UUID, *, limit: int = 100, offset: int = 0
    ) -> list[DocumentCollection]:
        statement = (
            select(DocumentCollection)
            .where(DocumentCollection.user_id == user_id)
            .order_by(DocumentCollection.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(session.scalars(statement).all())
