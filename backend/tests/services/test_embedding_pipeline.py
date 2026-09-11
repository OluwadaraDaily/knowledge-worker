import pytest
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk
from app.db.models.index_config import IndexConfig
from app.services.embedding_pipeline import embed_and_store_chunks


class FakeProvider:
    model = "test-model"
    dimensions = 2

    def __init__(self, invalid_count: bool = False) -> None:
        self.batches: list[tuple[str, ...]] = []
        self.invalid_count = invalid_count

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        self.batches.append(texts)
        vectors = tuple((float(len(text)), 1.0) for text in texts)
        return vectors[:-1] if self.invalid_count else vectors


class FakeSession:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def _config() -> IndexConfig:
    return IndexConfig(
        name="test",
        chunking_strategy="fixed_tokens",
        embedding_model="test-model",
        embedding_dimensions=2,
    )


def test_embed_and_store_chunks_batches_and_assigns_vectors() -> None:
    provider = FakeProvider()
    chunks = (Chunk(content="one"), Chunk(content="two words"), Chunk(content="three"))
    session = FakeSession()

    result = embed_and_store_chunks(
        session, chunks, _config(), provider, batch_size=2  # type: ignore[arg-type]
    )

    assert provider.batches == [("one", "two words"), ("three",)]
    assert [chunk.embedding for chunk in result] == [[3.0, 1.0], [9.0, 1.0], [5.0, 1.0]]
    assert session.commits == 1


def test_embed_and_store_chunks_rolls_back_on_provider_count_mismatch() -> None:
    provider = FakeProvider(invalid_count=True)
    session = FakeSession()

    with pytest.raises(ValueError, match="vector count"):
        embed_and_store_chunks(
            session,
            (Chunk(content="one"),),
            _config(),
            provider,  # type: ignore[arg-type]
        )

    assert session.rollbacks == 1
