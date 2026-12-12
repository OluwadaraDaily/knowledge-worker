from datetime import UTC, datetime
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.retrieval import question_retrieval
from app.services.retrieval.metadata_retrieval import MetadataSearchResult
from app.services.retrieval.question_retrieval import (
    EmbeddingProviderUnavailableError,
    MetadataFilters,
    grounded_context,
    retrieve_for_question,
)
from app.services.retrieval.retrieval_results import normalize_result

SESSION = cast(Session, object())
PLAN = cast(ProcessingPlan, object())
PROVIDER = cast(EmbeddingProvider, object())


def _metadata_result() -> MetadataSearchResult:
    return MetadataSearchResult(
        document_id=uuid4(),
        title="Roadmap",
        document_type="plan",
        web_url=None,
        google_created_at=None,
        google_modified_at=datetime(2026, 12, 1, tzinfo=UTC),
        parent_folder_ids=(),
    )


def test_recency_questions_use_metadata_search_with_the_given_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def search(*_args: object, **kwargs: Any) -> tuple[MetadataSearchResult, ...]:
        calls.append(kwargs)
        return (_metadata_result(),)

    monkeypatch.setattr(question_retrieval, "search_by_metadata", search)

    strategy, results = retrieve_for_question(
        SESSION,
        uuid4(),
        "latest documents",
        PLAN,
        None,  # metadata search needs no embeddings
        top_k=3,
        filters=MetadataFilters(document_type="plan", sort_by="title"),
    )

    assert strategy == "metadata"
    assert [result.document_title for result in results] == ["Roadmap"]
    # The question asks for recency, so its sort wins over the filter's.
    assert calls[0]["document_type"] == "plan"
    assert calls[0]["sort_by"] == "modified_at"
    assert calls[0]["limit"] == 3


def test_filters_are_refused_for_questions_that_need_the_text() -> None:
    with pytest.raises(ValueError, match="only supported for metadata questions"):
        retrieve_for_question(
            SESSION,
            uuid4(),
            "what does the roadmap say about pricing",
            PLAN,
            PROVIDER,
            top_k=3,
            filters=MetadataFilters(title="Roadmap"),
        )


def test_default_filters_are_allowed_for_hybrid_questions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(question_retrieval, "search_hybrid", lambda *_args, **_kwargs: ())

    strategy, results = retrieve_for_question(
        SESSION, uuid4(), "pricing", PLAN, PROVIDER, top_k=3, filters=MetadataFilters()
    )

    assert (strategy, results) == ("hybrid", ())


def test_text_questions_without_an_embedding_provider_are_refused() -> None:
    with pytest.raises(EmbeddingProviderUnavailableError):
        retrieve_for_question(SESSION, uuid4(), "pricing", PLAN, None, top_k=3)


def test_a_metadata_only_result_is_described_by_its_metadata() -> None:
    context = grounded_context(normalize_result(_metadata_result(), "metadata"))

    assert (
        context.content
        == "Title: Roadmap\nDocument type: plan\nModified at: 2026-12-01T00:00:00+00:00"
    )
