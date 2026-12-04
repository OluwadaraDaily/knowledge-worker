import logging
import re
from dataclasses import dataclass
from typing import Literal

logger = logging.getLogger(__name__)

QueryStrategy = Literal["metadata", "vector", "hybrid"]


@dataclass(frozen=True, slots=True)
class QueryRoute:
    strategy: QueryStrategy
    sort_by: str | None = None
    descending: bool = True


# Metadata search ignores the question text, so it is used only for "latest documents"
# style questions where no other word narrows the result. Anything else ("which document
# mentions X", "latest pricing doc", "when was Y last edited") needs the text: hybrid.
_RECENCY_QUERY = re.compile(
    r"\b(?:latest|newest|most recent(?:ly (?:modified|edited|updated))?)"
    r" (?:docs?|documents?|files?|articles?|notes?)\b"
)


def route_query(query: str) -> QueryRoute:
    """Send recency questions about files to metadata search; everything else to hybrid."""
    normalized = " ".join(query.casefold().split())
    if not normalized:
        raise ValueError("query must not be empty")

    # Only our own matched phrase shape is logged, never the question text.
    if _RECENCY_QUERY.search(normalized):
        logger.info("Routed to metadata search sorted by recency")
        return QueryRoute(strategy="metadata", sort_by="modified_at")
    logger.info("Routed to hybrid search")
    return QueryRoute(strategy="hybrid")
