import pytest

from app.services.retrieval.query_routing import QueryRoute, route_query


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            "What is the most recently modified article?",
            QueryRoute(strategy="metadata", sort_by="modified_at"),
        ),
        ("Which documents are in the Research folder?", QueryRoute(strategy="metadata")),
        ("When was the design document created?", QueryRoute(strategy="metadata")),
        ("How does OAuth token refresh work?", QueryRoute(strategy="hybrid")),
    ],
)
def test_route_query_is_deterministic(query: str, expected: QueryRoute) -> None:
    assert route_query(query) == expected


def test_route_query_normalizes_whitespace_and_case() -> None:
    assert route_query("  LATEST   article  ") == QueryRoute(
        strategy="metadata", sort_by="modified_at"
    )


def test_route_query_rejects_empty_queries() -> None:
    with pytest.raises(ValueError, match="query"):
        route_query("  ")
