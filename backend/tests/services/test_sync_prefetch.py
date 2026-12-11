import pytest

from app.integrations.google.interfaces import GoogleDocsDocument
from app.services.document_processing.chunking import FixedTokenChunker
from app.services.synchronization.prefetch import (
    PrefetchedDocs,
    PrefetchedEmbeddings,
    prefetch_document,
)


class FakeDocs:
    def get_document(self, access_token: str, document_id: str) -> GoogleDocsDocument:
        assert access_token == "token"
        paragraph: dict[str, object] = {
            "paragraph": {"elements": [{"textRun": {"content": "alpha beta alpha beta\n"}}]}
        }
        return GoogleDocsDocument(document_id=document_id, title="t", body_content=(paragraph,))


class FakeProvider:
    model = "test-model"
    dimensions = 1

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        self.calls.append(texts)
        return tuple((float(len(text)),) for text in texts)


def test_prefetch_downloads_the_doc_and_embeds_each_distinct_chunk_once() -> None:
    provider = FakeProvider()

    result = prefetch_document(FakeDocs(), provider, FixedTokenChunker(2), "token", "doc-1")

    assert result.document.document_id == "doc-1"
    # "alpha beta" appears twice but is embedded once.
    assert provider.calls == [("alpha beta",)]
    assert result.vectors == {"alpha beta": (10.0,)}


def test_prefetched_embeddings_answer_known_texts_and_ask_the_provider_otherwise() -> None:
    provider = FakeProvider()
    embeddings = PrefetchedEmbeddings(provider, {"known": (1.0,)})

    assert embeddings.embed(("known", "known")) == ((1.0,), (1.0,))
    assert provider.calls == []
    assert embeddings.embed(("known", "new")) == ((5.0,), (3.0,))
    assert provider.calls == [("known", "new")]
    assert (embeddings.model, embeddings.dimensions) == ("test-model", 1)


def test_prefetched_docs_refuse_a_different_document() -> None:
    docs = PrefetchedDocs(GoogleDocsDocument(document_id="doc-1", title="t", body_content=()))

    assert docs.get_document("any", "doc-1").document_id == "doc-1"
    with pytest.raises(ValueError):
        docs.get_document("any", "doc-2")
