from typing import cast

import pytest
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.embedding_method import EmbeddingMethod
from app.services.document_processing.embedding_storage import embed_and_store_chunks
from app.services.document_processing.embeddings import EmbeddingProvider


class FakeProvider:
    model = "test-model"
    dimensions = 2

    def __init__(
        self,
        invalid_count: bool = False,
        invalid_dimension: bool = False,
        fail_on_batch: int | None = None,
    ) -> None:
        self.batches: list[tuple[str, ...]] = []
        self.invalid_count = invalid_count
        self.invalid_dimension = invalid_dimension
        self.fail_on_batch = fail_on_batch

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        self.batches.append(texts)
        if self.fail_on_batch == len(self.batches):
            raise TimeoutError("embedding provider timed out")
        vectors = tuple((float(len(text)), 1.0) for text in texts)
        if self.invalid_dimension:
            return tuple(vector[:-1] for vector in vectors)
        return vectors[:-1] if self.invalid_count else vectors


class FakeSession:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def _embedding_method() -> EmbeddingMethod:
    return EmbeddingMethod(name="test", model="test-model", dimensions=2)


def test_embed_and_store_chunks_batches_and_assigns_vectors() -> None:
    provider = FakeProvider()
    chunks = (Chunk(content="one"), Chunk(content="two words"), Chunk(content="three"))
    session = FakeSession()

    result = embed_and_store_chunks(
        cast(Session, session),
        chunks,
        _embedding_method(),
        cast(EmbeddingProvider, provider),
        batch_size=2,
    )

    assert provider.batches == [("one", "two words"), ("three",)]
    assert [chunk.embedding for chunk in result] == [[3.0, 1.0], [9.0, 1.0], [5.0, 1.0]]
    assert session.commits == 1


def test_embed_and_store_chunks_rejects_nonpositive_batch_size() -> None:
    with pytest.raises(ValueError, match="batch_size"):
        embed_and_store_chunks(
            cast(Session, FakeSession()),
            (Chunk(content="one"),),
            _embedding_method(),
            cast(EmbeddingProvider, FakeProvider()),
            batch_size=0,
        )


def test_embed_and_store_chunks_rolls_back_on_provider_count_mismatch() -> None:
    provider = FakeProvider(invalid_count=True)
    session = FakeSession()

    with pytest.raises(ValueError, match="vector count"):
        embed_and_store_chunks(
            cast(Session, session),
            (Chunk(content="one"),),
            _embedding_method(),
            cast(EmbeddingProvider, provider),
        )

    assert session.rollbacks == 1


@pytest.mark.parametrize(
    ("invalid_dimension", "fail_on_batch", "message"),
    [
        (True, None, "vector dimension"),
        (False, 2, "embedding provider timed out"),
    ],
)
def test_embed_and_store_chunks_rolls_back_on_batch_failure(
    invalid_dimension: bool, fail_on_batch: int | None, message: str
) -> None:
    provider = FakeProvider(invalid_dimension=invalid_dimension, fail_on_batch=fail_on_batch)
    session = FakeSession()
    chunks = (Chunk(content="one"), Chunk(content="two"), Chunk(content="three"))

    with pytest.raises((ValueError, TimeoutError), match=message):
        embed_and_store_chunks(
            cast(Session, session),
            chunks,
            _embedding_method(),
            cast(EmbeddingProvider, provider),
            batch_size=2,
        )

    assert session.commits == 0
    assert session.rollbacks == 1


@pytest.mark.parametrize(
    ("provider", "message"),
    [
        (type("WrongModelProvider", (), {"model": "other", "dimensions": 2})(), "model"),
        (
            type("WrongDimensionsProvider", (), {"model": "test-model", "dimensions": 3})(),
            "dimensions",
        ),
    ],
)
def test_embed_and_store_chunks_rejects_provider_configuration_mismatch(
    provider: object, message: str
) -> None:
    session = FakeSession()

    with pytest.raises(ValueError, match=message):
        embed_and_store_chunks(
            cast(Session, session),
            (Chunk(content="one"),),
            _embedding_method(),
            cast(EmbeddingProvider, provider),
        )

    assert session.commits == 0
    assert session.rollbacks == 0
