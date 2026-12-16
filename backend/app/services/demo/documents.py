"""The sample docs as a demo visitor reads them in the app."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.document import Document
from app.db.models.document_content import DocumentContent
from app.services.demo.seeding import SAMPLE_FILE_PREFIX


@dataclass(frozen=True, slots=True)
class DemoDocument:
    slug: str
    title: str
    content: str


def list_demo_documents(session: Session, demo_user_id: UUID) -> list[DemoDocument]:
    """Every seeded sample doc, in file order (they are numbered)."""
    rows = session.execute(
        select(Document.google_file_id, Document.title, DocumentContent.content)
        .join(DocumentContent, DocumentContent.document_id == Document.id)
        .where(
            Document.user_id == demo_user_id,
            Document.google_file_id.startswith(SAMPLE_FILE_PREFIX),
        )
        .order_by(Document.google_file_id)
    ).all()
    return [
        DemoDocument(slug=file_id.removeprefix(SAMPLE_FILE_PREFIX), title=title, content=content)
        for file_id, title, content in rows
    ]


def find_demo_document(session: Session, demo_user_id: UUID, slug: str) -> DemoDocument | None:
    return next(
        (
            document
            for document in list_demo_documents(session, demo_user_id)
            if document.slug == slug
        ),
        None,
    )
