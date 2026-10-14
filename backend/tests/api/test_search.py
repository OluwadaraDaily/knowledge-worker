from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.embeddings import get_embedding_provider
from app.api.dependencies.google import get_optional_google_connection
from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_session
from app.main import create_app


class SearchSession:
    def __init__(self, processing_plan: ProcessingPlan) -> None:
        self.processing_plan = processing_plan

    def scalar(self, _statement: object) -> ProcessingPlan:
        return self.processing_plan


class FailingProvider:
    model = "test-model"
    dimensions = 2

    def embed(self, _texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        raise TimeoutError("provider timeout")


def _connection() -> GoogleConnection:
    return GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )


def _config() -> ProcessingPlan:
    return ProcessingPlan(
        id=uuid4(),
        name="test",
        chunking_method=ChunkingMethod(
            id=uuid4(), name="fixed", method="fixed_tokens", chunk_size=500, chunk_overlap=50
        ),
        embedding_method=EmbeddingMethod(
            id=uuid4(), name="test-model", model="test-model", dimensions=2
        ),
    )


def test_vector_search_reports_unconfigured_provider() -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: object()
    app.dependency_overrides[get_optional_google_connection] = lambda: object()
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/search/vector",
                params={"query": "test", "processing_plan_id": str(uuid4())},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"detail": "Embedding provider is not configured"}


def test_active_processing_plan_returns_id_and_name() -> None:
    app = create_app()
    config = _config()
    app.dependency_overrides[get_session] = lambda: SearchSession(config)
    app.dependency_overrides[get_optional_google_connection] = _connection
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/search/processing-plans/active")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {"id": str(config.id), "name": "test"}


def test_vector_search_requires_google_connection() -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: object()
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/search/vector",
                params={"query": "test", "processing_plan_id": str(uuid4())},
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
                params={"query": "test", "processing_plan_id": str(uuid4())},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Google account is not connected"}


@pytest.mark.parametrize(
    "path",
    ["/api/v1/search/vector", "/api/v1/search/hybrid"],
)
def test_embedding_search_reports_provider_failure(path: str) -> None:
    app = create_app()
    connection = _connection()
    config = _config()
    app.dependency_overrides[get_session] = lambda: SearchSession(config)
    app.dependency_overrides[get_optional_google_connection] = lambda: connection
    app.dependency_overrides[get_embedding_provider] = FailingProvider
    try:
        with TestClient(app) as client:
            response = client.get(
                path,
                params={"query": "test", "processing_plan_id": str(config.id)},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    search_name = path.rsplit("/", 1)[-1].capitalize()
    assert response.json() == {"detail": f"{search_name} search is temporarily unavailable"}
