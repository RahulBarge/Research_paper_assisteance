from uuid import uuid4

from sqlalchemy.orm import Session

from app.models import Document, DocumentCollection, ProcessingStatus, User
from app.repositories.documents import CollectionRepository, DocumentRepository


def test_document_and_collection_repositories(db_session: Session) -> None:
    user = User(email="researcher@example.org", display_name="Researcher")
    db_session.add(user)
    db_session.flush()

    collection = DocumentCollection(user_id=user.id, name="Transformer papers")
    CollectionRepository().add(db_session, collection)
    document = Document(
        collection_id=collection.id,
        user_id=user.id,
        filename="paper.pdf",
        source_type="pdf",
        status=ProcessingStatus.READY,
    )
    DocumentRepository().add(db_session, document)
    db_session.commit()

    assert CollectionRepository().list_for_user(db_session, user.id) == [collection]
    assert DocumentRepository().list_by_collection(db_session, collection.id) == [document]
    assert DocumentRepository().get(db_session, document.id) == document


def test_model_defaults_and_foreign_keys_are_registered(db_session: Session) -> None:
    user = User(email=f"{uuid4()}@example.org")
    db_session.add(user)
    db_session.flush()
    document = Document(user_id=user.id, filename="notes.txt", source_type="txt")
    db_session.add(document)
    db_session.flush()

    assert document.status == ProcessingStatus.UPLOADING
    assert document.id is not None
