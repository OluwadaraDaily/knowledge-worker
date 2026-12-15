import shutil
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.user import User
from app.services.demo.seeding import SAMPLE_DOCS_DIR, seed_demo

SETTINGS = Settings(embedding_model="text-embedding-3-small", embedding_dimensions=1536)


class CountingProvider:
    model = SETTINGS.embedding_model
    dimensions = SETTINGS.embedding_dimensions

    def __init__(self, fail_on: str | None = None) -> None:
        self.embedded = 0
        self.fail_on = fail_on

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        if self.fail_on and any(self.fail_on in text for text in texts):
            raise RuntimeError("embedding failed")
        self.embedded += len(texts)
        return tuple((1.0,) + (0.0,) * (self.dimensions - 1) for _ in texts)


@pytest.fixture
def docs_dir(tmp_path: Path) -> Path:
    shutil.copytree(SAMPLE_DOCS_DIR, tmp_path / "docs")
    return tmp_path / "docs"


def _ready_chunks(session: Session, user_id: object) -> int:
    return (
        session.scalar(
            select(func.count(Chunk.id))
            .join(DocumentChunkSet, Chunk.document_chunk_set_id == DocumentChunkSet.id)
            .join(Document, DocumentChunkSet.document_id == Document.id)
            .where(Document.user_id == user_id, DocumentChunkSet.status == "ready")
        )
        or 0
    )


def test_seeding_twice_stores_the_same_rows_and_embeds_nothing_new(
    session: Session, docs_dir: Path
) -> None:
    provider = CountingProvider()
    first = seed_demo(session, SETTINGS, provider, docs_dir)
    chunks = _ready_chunks(session, first.user_id)
    embedded = provider.embedded

    second = seed_demo(session, SETTINGS, provider, docs_dir)

    assert (first.documents, first.failed) == (4, 0)
    assert second.user_id == first.user_id
    assert chunks > 0 and _ready_chunks(session, second.user_id) == chunks
    assert provider.embedded == embedded
    titles = session.scalars(
        select(Document.title).where(Document.user_id == first.user_id).order_by(Document.title)
    ).all()
    assert titles[0] == "Larkspur Coffee Roasters: Company history"
    assert len(titles) == 4


def test_an_edited_sample_doc_is_embedded_again_alone(session: Session, docs_dir: Path) -> None:
    provider = CountingProvider()
    seed_demo(session, SETTINGS, provider, docs_dir)
    before = provider.embedded
    refund_policy = docs_dir / "02-refund-policy.md"
    refund_policy.write_text(refund_policy.read_text() + "\nA new closing line.\n")

    seed_demo(session, SETTINGS, provider, docs_dir)

    assert 0 < provider.embedded - before < before


def test_one_failing_doc_does_not_stop_the_others(session: Session, docs_dir: Path) -> None:
    result = seed_demo(session, SETTINGS, CountingProvider(fail_on="Morning Field"), docs_dir)

    assert result.failed >= 1
    assert result.failed < result.documents


def test_demo_data_stays_with_the_demo_user_and_leaves_the_active_plan_alone(
    session: Session, docs_dir: Path
) -> None:
    owner = User(email="owner@example.com")
    session.add(owner)
    session.commit()
    active_before = session.scalar(select(ProcessingPlan.id).where(ProcessingPlan.is_active))

    result = seed_demo(session, SETTINGS, CountingProvider(), docs_dir)

    assert result.user_id != owner.id
    assert _ready_chunks(session, owner.id) == 0
    assert (
        session.scalar(select(ProcessingPlan.id).where(ProcessingPlan.is_active)) == active_before
    )


def test_seeding_without_sample_docs_fails_before_writing(session: Session, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        seed_demo(session, SETTINGS, CountingProvider(), tmp_path)

    assert session.scalar(select(User).where(User.email == "demo@demo.invalid")) is None
