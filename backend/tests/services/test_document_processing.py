from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.chunking_method import ChunkingMethod
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing import document_processing
from app.services.document_processing.chunking import DocumentChunk
from app.services.document_processing.embeddings import EmbeddingProvider


class FakeSession:
    def __init__(self) -> None:
        self.commits = 0
        self.executed: list[object] = []

    def execute(self, statement: object) -> None:
        self.executed.append(statement)

    def commit(self) -> None:
        self.commits += 1


class FakeChunker:
    def __init__(self) -> None:
        self.contents: list[str] = []

    def chunk(self, content: str) -> tuple[DocumentChunk, ...]:
        self.contents.append(content)
        return (DocumentChunk(0, content, len(content.split())),)


class FakeProvider:
    model = "test-model"
    dimensions = 2


def _document() -> Document:
    return Document(id=UUID(int=1), user_id=UUID(int=2), google_file_id="doc-1")


def _config() -> ProcessingPlan:
    chunking_method = ChunkingMethod(
        id=UUID(int=5),
        name="fixed-500-50",
        method="fixed_tokens",
        chunk_size=500,
        chunk_overlap=50,
    )
    embedding_method = EmbeddingMethod(
        id=UUID(int=6), name="test-model", model="test-model", dimensions=2
    )
    return ProcessingPlan(
        id=UUID(int=4),
        name="fixed",
        chunking_method=chunking_method,
        embedding_method=embedding_method,
    )


def _index(chunks: tuple[Chunk, ...]) -> DocumentChunkSet:
    result = DocumentChunkSet(
        id=UUID(int=3),
        document_id=UUID(int=1),
        processing_plan_id=UUID(int=4),
        content_hash="hash",
        status="pending",
    )
    for chunk in chunks:
        chunk.document_chunk_set_id = result.id
    return result


def test_create_document_chunk_set_embeds_missing_vectors_and_marks_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    chunker = FakeChunker()
    chunk = Chunk(content="one two")
    document_chunk_set = _index((chunk,))
    calls: list[tuple[object, ...]] = []

    def fake_persist(*args: object) -> tuple[DocumentChunkSet, tuple[Chunk, ...]]:
        calls.append(args)
        return document_chunk_set, (chunk,)

    def fake_embed(*args: object) -> tuple[Chunk, ...]:
        calls.append(args)
        chunk.embedding = [1.0, 2.0]
        return (chunk,)

    monkeypatch.setattr(document_processing, "persist_document_chunk_set", fake_persist)
    monkeypatch.setattr(document_processing, "embed_and_store_chunks", fake_embed)

    result_index, result_chunks = document_processing.create_document_chunk_set(
        cast(Session, session),
        _document(),
        "one two",
        "hash",
        _config(),
        chunker,
        cast(EmbeddingProvider, FakeProvider()),
    )

    assert result_index.status == "ready"
    assert result_chunks == (chunk,)
    assert chunk.embedding == [1.0, 2.0]
    assert len(calls) == 2
    assert session.commits == 2
    # Chunk sets for older content versions of this document are deleted.
    [stale_cleanup] = session.executed
    sql = str(stale_cleanup)
    assert sql.startswith("DELETE FROM document_chunk_sets")
    assert "document_chunk_sets.content_hash !=" in sql


def test_create_document_chunk_set_rerun_skips_chunks_that_already_have_vectors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    chunker = FakeChunker()
    chunk = Chunk(content="one two", embedding=[1.0, 2.0])
    document_chunk_set = _index((chunk,))
    embed_calls = 0

    monkeypatch.setattr(
        document_processing,
        "persist_document_chunk_set",
        lambda *args: (document_chunk_set, (chunk,)),
    )

    def fake_embed(*args: object) -> tuple[Chunk, ...]:
        nonlocal embed_calls
        embed_calls += 1
        return (chunk,)

    monkeypatch.setattr(document_processing, "embed_and_store_chunks", fake_embed)

    document_processing.create_document_chunk_set(
        cast(Session, session),
        _document(),
        "one two",
        "hash",
        _config(),
        chunker,
        cast(EmbeddingProvider, FakeProvider()),
    )

    assert embed_calls == 0
    assert session.commits == 1


def test_create_document_chunk_set_marks_failed_when_embedding_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    chunk = Chunk(content="one two")
    document_chunk_set = _index((chunk,))

    monkeypatch.setattr(
        document_processing,
        "persist_document_chunk_set",
        lambda *args: (document_chunk_set, (chunk,)),
    )

    def fail_embed(*args: object) -> tuple[Chunk, ...]:
        raise TimeoutError("provider timed out")

    monkeypatch.setattr(document_processing, "embed_and_store_chunks", fail_embed)

    with pytest.raises(TimeoutError, match="provider timed out"):
        document_processing.create_document_chunk_set(
            cast(Session, session),
            _document(),
            "one two",
            "hash",
            _config(),
            FakeChunker(),
            cast(EmbeddingProvider, FakeProvider()),
        )

    assert document_chunk_set.status == "failed"
    assert session.commits == 2


def test_create_document_chunk_set_can_retry_a_failed_set_without_recreating_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    chunk = Chunk(content="one two")
    document_chunk_set = _index((chunk,))
    embed_attempts = 0

    monkeypatch.setattr(
        document_processing,
        "persist_document_chunk_set",
        lambda *args: (document_chunk_set, (chunk,)),
    )

    def retryable_embed(*args: object) -> tuple[Chunk, ...]:
        nonlocal embed_attempts
        embed_attempts += 1
        if embed_attempts == 1:
            raise TimeoutError("provider timed out")
        chunk.embedding = [1.0, 2.0]
        return (chunk,)

    monkeypatch.setattr(document_processing, "embed_and_store_chunks", retryable_embed)
    arguments = (
        cast(Session, session),
        _document(),
        "one two",
        "hash",
        _config(),
        FakeChunker(),
        cast(EmbeddingProvider, FakeProvider()),
    )

    with pytest.raises(TimeoutError):
        document_processing.create_document_chunk_set(*arguments)
    result_index, result_chunks = document_processing.create_document_chunk_set(*arguments)

    assert embed_attempts == 2
    assert result_index.status == "ready"
    assert result_chunks == (chunk,)
