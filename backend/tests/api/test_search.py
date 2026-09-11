from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.dependencies.google import get_optional_google_connection
from app.db.session import get_session
from app.main import create_app


def test_vector_search_reports_unconfigured_provider() -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: object()
    app.dependency_overrides[get_optional_google_connection] = lambda: object()
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/search/vector",
                params={"query": "test", "index_config_id": str(uuid4())},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"detail": "Embedding provider is not configured"}


def test_vector_search_requires_google_connection() -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: object()
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/search/vector",
                params={"query": "test", "index_config_id": str(uuid4())},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Google account is not connected"}


def test_keyword_search_requires_google_connection() -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: object()
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/search/keyword",
                params={"query": "test", "index_config_id": str(uuid4())},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Google account is not connected"}
