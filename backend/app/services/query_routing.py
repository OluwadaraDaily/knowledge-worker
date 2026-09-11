from dataclasses import dataclass
from typing import Literal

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

    if any(term in normalized for term in _RECENCY_TERMS):
        return QueryRoute(strategy="metadata", sort_by="modified_at")
    if any(term in normalized for term in _METADATA_TERMS):
        return QueryRoute(strategy="metadata")
    return QueryRoute(strategy="hybrid")
