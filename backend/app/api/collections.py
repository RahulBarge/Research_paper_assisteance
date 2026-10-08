"""Collection creation, listing, and document management."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.cache import RedisCacheService
from app.models.document import Document, DocumentCollection
from app.retrieval.qdrant import QdrantVectorStore
from app.schemas.collections import (
    CollectionCreate,
    CollectionDetailResponse,
    CollectionDocumentResponse,
    CollectionResponse,
    CollectionUpdate,
)

router = APIRouter(prefix="/collections", tags=["collections"])


def _document_count(session: Session, collection_id: UUID) -> int:
    return int(session.scalar(select(func.count()).select_from(Document).where(Document.collection_id == collection_id)) or 0)


@router.post("", response_model=CollectionResponse, status_code=201)
def create_collection(request: CollectionCreate, session: Session = Depends(get_db)) -> CollectionResponse:
    collection = DocumentCollection(name=request.name.strip(), description=request.description)
    session.add(collection)
    session.commit()
    session.refresh(collection)
    return CollectionResponse.model_validate(collection, from_attributes=True).model_copy(
        update={"document_count": 0}
    )


@router.get("", response_model=list[CollectionResponse])
def list_collections(
    session: Session = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[CollectionResponse]:
    rows = session.scalars(
        select(DocumentCollection).order_by(DocumentCollection.updated_at.desc()).offset(offset).limit(limit)
    ).all()
    return [
        CollectionResponse.model_validate(row, from_attributes=True).model_copy(
            update={"document_count": _document_count(session, row.id)}
        )
        for row in rows
    ]


@router.get("/{collection_id}", response_model=CollectionDetailResponse)
def get_collection(collection_id: UUID, session: Session = Depends(get_db)) -> CollectionDetailResponse:
    collection = session.get(DocumentCollection, collection_id)
    if collection is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    documents = session.scalars(
        select(Document).where(Document.collection_id == collection_id).order_by(Document.created_at.desc())
    ).all()
    return CollectionDetailResponse(
        id=collection.id,
        name=collection.name,
        description=collection.description,
        created_at=collection.created_at,
        updated_at=collection.updated_at,
        document_count=len(documents),
        documents=[
            CollectionDocumentResponse(
                id=document.id,
                filename=document.filename,
                title=document.title,
                status=document.status.value,
                source_type=document.source_type,
            )
            for document in documents
        ],
    )


@router.patch("/{collection_id}", response_model=CollectionResponse)
def update_collection(
    collection_id: UUID, request: CollectionUpdate, session: Session = Depends(get_db)
) -> CollectionResponse:
    collection = session.get(DocumentCollection, collection_id)
    if collection is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    for field, value in request.model_dump(exclude_unset=True).items():
        setattr(collection, field, value.strip() if field == "name" and value is not None else value)
    session.commit()
    session.refresh(collection)
    return CollectionResponse.model_validate(collection, from_attributes=True).model_copy(
        update={"document_count": _document_count(session, collection_id)}
    )


@router.delete("/{collection_id}", status_code=204)
def delete_collection(collection_id: UUID, session: Session = Depends(get_db)) -> None:
    collection = session.get(DocumentCollection, collection_id)
    if collection is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    try:
        QdrantVectorStore().delete_collection_documents(collection_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Collection vectors could not be removed; try again") from exc
    session.delete(collection)
    session.commit()
    RedisCacheService().invalidate_answers()
