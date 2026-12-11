"""Download, chunk and embed Docs in worker threads ahead of the sync loop.

Workers only make network calls and never touch the database session. The sync loop
hands their results to the normal ingestion and indexing code through the two
stand-ins below; if a result is missing, that code makes the calls itself.
"""

from dataclasses import dataclass

from app.integrations.google.interfaces import GoogleDocsDocument, GoogleDocsDocumentFetcher
from app.services.document_processing.chunking import Chunker
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.ingestion.document_normalization import normalize_google_document

EMBEDDING_BATCH_SIZE = 100


@dataclass(frozen=True, slots=True)
class PrefetchedDocument:
    document: GoogleDocsDocument
    vectors: dict[str, tuple[float, ...]]


def prefetch_document(
    docs_client: GoogleDocsDocumentFetcher,
    provider: EmbeddingProvider,
    chunker: Chunker,
    access_token: str,
    document_id: str,
) -> PrefetchedDocument:
    """Fetch one Doc and embed its chunks; safe to run in a worker thread."""
    document = docs_client.get_document(access_token, document_id)
    texts = tuple(
        dict.fromkeys(chunk.content for chunk in chunker.chunk(normalize_google_document(document)))
    )
    vectors: dict[str, tuple[float, ...]] = {}
    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[start : start + EMBEDDING_BATCH_SIZE]
        vectors.update(zip(batch, provider.embed(batch), strict=True))
    return PrefetchedDocument(document, vectors)


class PrefetchedDocs:
    """A Docs fetcher that returns the already downloaded Doc."""

    def __init__(self, document: GoogleDocsDocument) -> None:
        self._document = document

    def get_document(self, access_token: str, document_id: str) -> GoogleDocsDocument:
        del access_token
        if document_id != self._document.document_id:
            raise ValueError("Prefetched document does not match the requested id")
        return self._document


class PrefetchedEmbeddings:
    """An embedding provider that answers from prefetched vectors, else asks the real one."""

    def __init__(self, provider: EmbeddingProvider, vectors: dict[str, tuple[float, ...]]) -> None:
        self._provider = provider
        self._vectors = vectors

    @property
    def model(self) -> str:
        return self._provider.model

    @property
    def dimensions(self) -> int:
        return self._provider.dimensions

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        if all(text in self._vectors for text in texts):
            return tuple(self._vectors[text] for text in texts)
        return self._provider.embed(texts)
