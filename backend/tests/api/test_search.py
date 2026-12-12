from collections.abc import Callable
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies.embeddings import get_embedding_provider
from app.api.dependencies.google import get_optional_google_connection
from app.api.routes import search as search_module
from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_session
from app.main import create_app


class SearchSession:
    def __init__(self, processing_plan: ProcessingPlan | None) -> None:
        self.processing_plan = processing_plan

    def scalar(self, _statement: object) -> ProcessingPlan | None:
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


def _get(path: str, session: object, **params: str) -> Any:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_optional_google_connection] = _connection
    app.dependency_overrides[get_embedding_provider] = FailingProvider
    try:
        with TestClient(app) as client:
            return client.get(path, params=params)
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("path", ["vector", "keyword", "hybrid"])
def test_search_reports_an_unknown_processing_plan(path: str) -> None:
    response = _get(
        f"/api/v1/search/{path}",
        SearchSession(None),
        query="test",
        processing_plan_id=str(uuid4()),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Processing plan was not found"}


def test_active_processing_plan_reports_when_none_is_active() -> None:
    response = _get("/api/v1/search/processing-plans/active", SearchSession(None))

    assert response.status_code == 404
    assert response.json() == {"detail": "No active processing plan is available"}


def _raise(error: Exception) -> Callable[..., object]:
    def search(*_args: object, **_kwargs: object) -> object:
        raise error

    return search


@pytest.mark.parametrize(
    ("path", "function"),
    [("keyword", "search_by_keyword"), ("metadata", "search_by_metadata")],
)
def test_search_rejects_bad_input_and_hides_database_failures(
    monkeypatch: pytest.MonkeyPatch, path: str, function: str
) -> None:
    config = _config()
    params = {"query": "test", "processing_plan_id": str(config.id)}

    monkeypatch.setattr(search_module, function, _raise(ValueError("unsupported sort field")))
    rejected = _get(f"/api/v1/search/{path}", SearchSession(config), **params)
    monkeypatch.setattr(search_module, function, _raise(SQLAlchemyError("password=secret")))
    failed = _get(f"/api/v1/search/{path}", SearchSession(config), **params)

    assert rejected.status_code == 422
    assert rejected.json() == {"detail": "unsupported sort field"}
    assert failed.status_code == 503
    assert failed.json() == {"detail": f"{path.capitalize()} search is temporarily unavailable"}
    assert "secret" not in failed.text
