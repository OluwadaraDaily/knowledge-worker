import pytest

from app.services.retrieval.query_routing import QueryRoute, route_query

RECENCY = QueryRoute(strategy="metadata", sort_by="modified_at")
HYBRID = QueryRoute(strategy="hybrid")


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("What is the most recently modified article?", RECENCY),
        ("Show me my newest documents", RECENCY),
        ("latest doc?", RECENCY),
        ("How does OAuth token refresh work?", HYBRID),
        # Content questions: metadata search would drop the words that matter.
        ("Which document mentions the refund policy?", HYBRID),
        ("When was the launch date moved?", HYBRID),
        ("Which documents are in the Research folder?", HYBRID),
        ("What's the latest on the hiring plan?", HYBRID),
        ("What is in the latest pricing doc?", HYBRID),
        ("When was the budget last modified?", HYBRID),
    ],
)
def test_route_query_is_deterministic(query: str, expected: QueryRoute) -> None:
    assert route_query(query) == expected


def test_route_query_normalizes_whitespace_and_case() -> None:
    assert route_query("  LATEST   article  ") == RECENCY


def test_route_query_rejects_empty_queries() -> None:
    with pytest.raises(ValueError, match="query"):
        route_query("  ")
