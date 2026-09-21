from datetime import UTC, datetime
from uuid import UUID

from app.services.retrieval.keyword_retrieval import KeywordSearchResult
from app.services.retrieval.metadata_retrieval import MetadataSearchResult
from app.services.retrieval.retrieval_results import normalize_result


def test_normalize_chunk_result_preserves_search_fields() -> None:
    result = KeywordSearchResult(
        chunk_id=UUID(int=1),
        document_id=UUID(int=2),
        document_title="Research",
        heading="Intro",
        content="body",
        chunk_number=3,
        web_url="https://docs.google.com/document/d/doc-1",
        score=0.8,
    )

    normalized = normalize_result(result, "keyword")

    assert normalized.strategy == "keyword"
    assert normalized.chunk_id == UUID(int=1)
    assert normalized.score == 0.8
    assert normalized.document_type is None


def test_normalize_metadata_result_preserves_document_fields() -> None:
    modified_at = datetime(2026, 9, 1, tzinfo=UTC)
    result = MetadataSearchResult(
        document_id=UUID(int=2),
        title="Research",
        document_type="article",
        web_url="https://docs.google.com/document/d/doc-1",
        google_created_at=None,
        google_modified_at=modified_at,
        parent_folder_ids=("folder-1",),
    )

    normalized = normalize_result(result, "metadata")

    assert normalized.strategy == "metadata"
    assert normalized.chunk_id is None
    assert normalized.document_title == "Research"
    assert normalized.document_type == "article"
    assert normalized.google_modified_at == modified_at
    assert normalized.parent_folder_ids == ("folder-1",)
