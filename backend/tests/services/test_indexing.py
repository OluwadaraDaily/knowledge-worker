from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.document import Document
from app.db.models.document_index import DocumentIndex
from app.db.models.index_config import IndexConfig
from app.services.indexing import orchestration as indexing
from app.services.indexing.chunking import DocumentChunk
from app.services.indexing.embeddings import EmbeddingProvider


class FakeSession:
    def __init__(self) -> None:
        self.commits = 0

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


def _config() -> IndexConfig:
    return IndexConfig(
        id=UUID(int=4),
        name="fixed",
        chunking_strategy="fixed_tokens",
        embedding_model="test-model",
        embedding_dimensions=2,
    )


def _index(chunks: tuple[Chunk, ...]) -> DocumentIndex:
    result = DocumentIndex(
        id=UUID(int=3),
        document_id=UUID(int=1),
        index_config_id=UUID(int=4),
        content_hash="hash",
        status="pending",
    )
    for chunk in chunks:
        chunk.document_index_id = result.id
    return result


def test_index_document_embeds_missing_vectors_and_marks_index_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    chunker = FakeChunker()
    chunk = Chunk(content="one two")
    document_index = _index((chunk,))
    calls: list[tuple[object, ...]] = []

    def fake_persist(*args: object) -> tuple[DocumentIndex, tuple[Chunk, ...]]:
        calls.append(args)
        return document_index, (chunk,)

    def fake_embed(*args: object) -> tuple[Chunk, ...]:
        calls.append(args)
        chunk.embedding = [1.0, 2.0]
        return (chunk,)

    monkeypatch.setattr(indexing, "persist_document_chunks", fake_persist)
    monkeypatch.setattr(indexing, "embed_and_store_chunks", fake_embed)

    result_index, result_chunks = indexing.index_document(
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


def test_index_document_rerun_skips_chunks_that_already_have_vectors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    chunker = FakeChunker()
    chunk = Chunk(content="one two", embedding=[1.0, 2.0])
    document_index = _index((chunk,))
    embed_calls = 0

    monkeypatch.setattr(
        indexing,
        "persist_document_chunks",
        lambda *args: (document_index, (chunk,)),
    )

    def fake_embed(*args: object) -> tuple[Chunk, ...]:
        nonlocal embed_calls
        embed_calls += 1
        return (chunk,)

    monkeypatch.setattr(indexing, "embed_and_store_chunks", fake_embed)

    indexing.index_document(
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


def test_index_document_marks_index_failed_when_embedding_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    chunk = Chunk(content="one two")
    document_index = _index((chunk,))

    monkeypatch.setattr(
        indexing,
        "persist_document_chunks",
        lambda *args: (document_index, (chunk,)),
    )

    def fail_embed(*args: object) -> tuple[Chunk, ...]:
        raise TimeoutError("provider timed out")

    monkeypatch.setattr(indexing, "embed_and_store_chunks", fail_embed)

    with pytest.raises(TimeoutError, match="provider timed out"):
        indexing.index_document(
            cast(Session, session),
            _document(),
            "one two",
            "hash",
            _config(),
            FakeChunker(),
            cast(EmbeddingProvider, FakeProvider()),
        )

    assert document_index.status == "failed"
    assert session.commits == 2


def test_index_document_can_retry_a_failed_index_without_recreating_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    chunk = Chunk(content="one two")
    document_index = _index((chunk,))
    embed_attempts = 0

    monkeypatch.setattr(
        indexing,
        "persist_document_chunks",
        lambda *args: (document_index, (chunk,)),
    )

    def retryable_embed(*args: object) -> tuple[Chunk, ...]:
        nonlocal embed_attempts
        embed_attempts += 1
        if embed_attempts == 1:
            raise TimeoutError("provider timed out")
        chunk.embedding = [1.0, 2.0]
        return (chunk,)

    monkeypatch.setattr(indexing, "embed_and_store_chunks", retryable_embed)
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
        indexing.index_document(*arguments)
    result_index, result_chunks = indexing.index_document(*arguments)

    assert embed_attempts == 2
    assert result_index.status == "ready"
    assert result_chunks == (chunk,)
