import logging
from dataclasses import dataclass
from typing import Literal

logger = logging.getLogger(__name__)

QueryStrategy = Literal["metadata", "vector", "hybrid"]


@dataclass(frozen=True, slots=True)
class QueryRoute:
    strategy: QueryStrategy
    sort_by: str | None = None
    descending: bool = True


_RECENCY_TERMS = (
    "most recently",
    "recently modified",
    "latest",
    "newest",
    "most recent",
    "last modified",
)
_METADATA_TERMS = (
    "which document",
    "what document",
    "documents in ",
    "files in ",
    "folder",
    "document type",
    "created on",
    "modified on",
    "when was",
)


def route_query(query: str) -> QueryRoute:
    """Route obvious metadata questions deterministically; use hybrid otherwise."""
    normalized = " ".join(query.casefold().split())
    if not normalized:
        raise ValueError("query must not be empty")

    # Only our own matched term is logged, never the question text.
    if term := next((term for term in _RECENCY_TERMS if term in normalized), None):
        logger.info("Routed to metadata search sorted by recency (matched %r)", term)
        return QueryRoute(strategy="metadata", sort_by="modified_at")
    if term := next((term for term in _METADATA_TERMS if term in normalized), None):
        logger.info("Routed to metadata search (matched %r)", term)
        return QueryRoute(strategy="metadata")
    logger.info("Routed to hybrid search (no metadata terms matched)")
    return QueryRoute(strategy="hybrid")
