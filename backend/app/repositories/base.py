"""Small synchronous repository base for SQLAlchemy-backed records."""

from typing import Generic, TypeVar
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    def __init__(self, model: type[ModelT]) -> None:
        self.model = model

    def get(self, session: Session, record_id: UUID) -> ModelT | None:
        return session.get(self.model, record_id)

    def list(self, session: Session, *, limit: int = 100, offset: int = 0) -> list[ModelT]:
        statement = select(self.model).offset(offset).limit(limit)
        return list(session.scalars(statement).all())

    def add(self, session: Session, record: ModelT) -> ModelT:
        session.add(record)
        session.flush()
        return record

    def delete(self, session: Session, record: ModelT) -> None:
        session.delete(record)
