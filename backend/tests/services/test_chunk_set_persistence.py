from typing import cast
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.chunk_set_persistence import persist_document_chunk_set
from app.services.document_processing.chunking import DocumentChunk


class FakeSession:
    def __init__(self) -> None:
        self.chunk_set: DocumentChunkSet | None = None
        self.added: list[object] = []
        self.commits = 0

    def scalar(self, _statement: object) -> DocumentChunkSet | None:
        return self.chunk_set

    def scalars(self, _statement: object) -> tuple[object, ...]:
        return ()

    def add(self, value: object) -> None:
        self.added.append(value)
        if isinstance(value, DocumentChunkSet):
            self.chunk_set = value

    def flush(self) -> None:
        assert self.chunk_set is not None
        self.chunk_set.id = UUID(int=3)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        raise AssertionError("rollback was not expected")


def test_persist_document_chunk_set_stores_order_heading_and_metadata() -> None:
    session = FakeSession()
    document = Document(id=UUID(int=1), user_id=UUID(int=2), google_file_id="doc-1")
    config = ProcessingPlan(
        id=UUID(int=4),
        name="fixed",
        chunking_method=ChunkingMethod(
            id=UUID(int=5),
            name="fixed",
            method="fixed_tokens",
            chunk_size=500,
            chunk_overlap=50,
        ),
        embedding_method=EmbeddingMethod(id=UUID(int=6), name="model", model="model", dimensions=3),
    )

    document_chunk_set, chunks = persist_document_chunk_set(
        cast(Session, session),
        document,
        config,
        "hash",
        (DocumentChunk(0, "one two", 2, "Intro"),),
    )

    # Not searchable or skippable until its embeddings exist.
    assert document_chunk_set.status == "pending"
    assert chunks[0].heading == "Intro"
    assert chunks[0].chunk_metadata == {"heading": "Intro"}
    assert session.commits == 1
