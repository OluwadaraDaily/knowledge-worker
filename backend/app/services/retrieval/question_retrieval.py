"""Find the evidence for a chat question and turn it into context for the answer."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.generation import GroundedContext
from app.services.retrieval.hybrid_retrieval import Reranker, search_hybrid
from app.services.retrieval.metadata_retrieval import search_by_metadata
from app.services.retrieval.query_routing import QueryStrategy, route_query
from app.services.retrieval.retrieval_results import NormalizedRetrievalResult, normalize_result


class EmbeddingProviderUnavailableError(RuntimeError):
    """The question needs a semantic search, but no embedding provider is configured."""


@dataclass(frozen=True, slots=True)
class MetadataFilters:
    title: str | None = None
    document_type: str | None = None
    folder_id: str | None = None
    modified_after: datetime | None = None
    modified_before: datetime | None = None
    sort_by: str = "modified_at"
    descending: bool = True


def retrieve_for_question(
    session: Session,
    user_id: UUID,
    question: str,
    processing_plan: ProcessingPlan,
    embedding_provider: EmbeddingProvider | None,
    *,
    top_k: int,
    filters: MetadataFilters | None = None,
    reranker: Reranker | None = None,
) -> tuple[QueryStrategy, tuple[NormalizedRetrievalResult, ...]]:
    """Route the question to metadata or hybrid search and return normalized results.

    Raises ValueError when filters are given for a question that is not about metadata.
    """
    route = route_query(question)
    given = filters or MetadataFilters()

    if route.strategy == "metadata":
        results = search_by_metadata(
            session,
            user_id,
            title=given.title,
            document_type=given.document_type,
            folder_id=given.folder_id,
            modified_after=given.modified_after,
            modified_before=given.modified_before,
            sort_by=route.sort_by or given.sort_by,
            descending=given.descending,
            limit=top_k,
        )
        return route.strategy, tuple(normalize_result(result, "metadata") for result in results)

    if embedding_provider is None:
        raise EmbeddingProviderUnavailableError("Embedding provider is not configured")
    if given != MetadataFilters():
        raise ValueError("filters are only supported for metadata questions")
    hybrid_results = search_hybrid(
        session,
        user_id,
        question,
        processing_plan,
        embedding_provider,
        top_k=top_k,
        reranker=reranker,
    )
    return route.strategy, tuple(normalize_result(result, "hybrid") for result in hybrid_results)


def grounded_context(result: NormalizedRetrievalResult) -> GroundedContext:
    """The answer's context for one result; metadata-only results describe the Doc instead."""
    source_id = result.chunk_id or result.document_id
    content = result.content
    if not content or not content.strip():
        metadata = [f"Title: {result.document_title}"]
        if result.document_type:
            metadata.append(f"Document type: {result.document_type}")
        if result.google_created_at:
            metadata.append(f"Created at: {result.google_created_at.isoformat()}")
        if result.google_modified_at:
            metadata.append(f"Modified at: {result.google_modified_at.isoformat()}")
        content = "\n".join(metadata)
    return GroundedContext(
        source_id=source_id,
        document_id=result.document_id,
        document_title=result.document_title,
        section=result.heading,
        content=content,
        web_url=result.web_url,
    )
