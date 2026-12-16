import json
import time
from collections.abc import Iterator
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_optional_embedding_provider
from app.api.dependencies.generation import get_llm_provider
from app.api.dependencies.google import get_optional_google_connection
from app.api.dependencies.viewer import Viewer, get_optional_viewer
from app.api.routes.drive_sync import drive_sync_router
from app.api.routes.evaluations import evaluations_router
from app.api.routes.google_drive import google_drive_router
from app.api.routes.search import search_router
from app.core.config import get_settings
from app.db.models.document import Document
from app.db.models.google_connection import GoogleConnection
from app.db.session import get_session
from app.main import create_app
from app.services.demo.seeding import seed_demo
from app.services.demo.sessions import DEMO_COOKIE, demo_user_id
from tests.db.test_demo_seed import SETTINGS, CountingProvider

KEY = Fernet.generate_key()


class RecordingLLM:
    model = "test-llm"

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def complete(self, messages: object) -> str:
        self.prompts.append(json.dumps(messages, default=str))
        return json.dumps({"answer": "", "citations": []})


@pytest.fixture
def app_for(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, RecordingLLM]]:
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", KEY.decode())
    get_settings.cache_clear()
    llm = RecordingLLM()
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_llm_provider] = lambda: llm
    app.dependency_overrides[get_optional_embedding_provider] = CountingProvider
    with TestClient(app) as client:
        yield client, llm
    app.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture
def seeded(session: Session) -> None:
    seed_demo(session, SETTINGS, CountingProvider())


def test_a_demo_visitor_asks_about_the_sample_docs(
    seeded: None, app_for: tuple[TestClient, RecordingLLM]
) -> None:
    client, llm = app_for

    started = client.post("/api/v1/demo/session")
    plan = client.get("/api/v1/search/processing-plans/active")
    answer = client.post(
        "/api/v1/chat",
        json={"question": "Who founded Larkspur?", "processing_plan_id": plan.json()["id"]},
    )

    assert started.status_code == 204
    assert "httponly" in started.headers["set-cookie"].lower()
    assert plan.status_code == 200
    assert plan.json()["name"] == "heading-aware-800--text-embedding-3-small-1536"
    assert answer.status_code == 200
    assert "Amara Osei" in llm.prompts[0]


def _routes_a_demo_must_not_reach() -> list[tuple[str, str]]:
    routes = [
        (method, "/api/v1" + route.path.replace("{", "").replace("}", ""))
        for router in (google_drive_router, drive_sync_router, evaluations_router, search_router)
        for route in router.routes
        if isinstance(route, APIRoute) and not route.path.endswith("/processing-plans/active")
        for method in route.methods or ()
    ]
    return [*routes, ("DELETE", "/api/v1/auth/google/data"), ("GET", "/api/v1/auth/google/verify")]


def test_a_demo_session_reaches_only_chat(
    seeded: None, app_for: tuple[TestClient, RecordingLLM]
) -> None:
    client, _ = app_for
    client.post("/api/v1/demo/session")
    routes = _routes_a_demo_must_not_reach()

    statuses = {route: client.request(*route).status_code for route in routes}

    assert len(routes) > 10
    assert set(statuses.values()) == {401}, statuses
    assert client.get("/api/v1/auth/google/status").json()["connected"] is False


@pytest.mark.parametrize(
    "cookie",
    [
        Fernet(KEY).encrypt_at_time(b"demo-session:old", int(time.time()) - 3601).decode(),
        Fernet(KEY).encrypt(b"something-else").decode(),
        Fernet(Fernet.generate_key()).encrypt(b"demo-session:forged").decode(),
        "not-a-token",
    ],
    ids=["expired", "other-payload", "other-key", "garbage"],
)
def test_a_bad_demo_cookie_is_refused(
    seeded: None, app_for: tuple[TestClient, RecordingLLM], cookie: str
) -> None:
    client, _ = app_for
    client.cookies.set(DEMO_COOKIE, cookie)

    assert client.get("/api/v1/search/processing-plans/active").status_code == 401


def test_no_demo_session_before_the_demo_is_seeded(
    app_for: tuple[TestClient, RecordingLLM],
) -> None:
    client, _ = app_for

    response = client.post("/api/v1/demo/session")

    assert response.status_code == 503
    assert DEMO_COOKIE not in response.headers.get("set-cookie", "")


def test_a_google_sign_in_wins_over_a_demo_cookie(session: Session) -> None:
    owner = SimpleNamespace(user_id=uuid4())

    viewer = get_optional_viewer(session, cast(GoogleConnection, owner), demo_session="any")

    assert viewer == Viewer(user_id=owner.user_id, demo=False)


def test_viewer_says_nobody_then_demo(
    seeded: None, app_for: tuple[TestClient, RecordingLLM]
) -> None:
    client, _ = app_for

    before = client.get("/api/v1/viewer").json()
    client.post("/api/v1/demo/session")
    after = client.get("/api/v1/viewer").json()

    assert before == {"kind": "none", "is_owner": False}
    assert after == {"kind": "demo", "is_owner": False}


@pytest.mark.parametrize(("email", "is_owner"), [("owner@example.com", True), ("b@x.com", False)])
def test_viewer_says_google_and_whether_it_is_the_owner(
    app_for: tuple[TestClient, RecordingLLM],
    monkeypatch: pytest.MonkeyPatch,
    email: str,
    is_owner: bool,
) -> None:
    client, _ = app_for
    monkeypatch.setenv("OWNER_EMAIL", "owner@example.com")
    get_settings.cache_clear()
    signed_in = SimpleNamespace(user_id=uuid4(), email=email)
    client.app.dependency_overrides[get_optional_google_connection] = lambda: signed_in  # type: ignore[attr-defined]

    assert client.get("/api/v1/viewer").json() == {"kind": "google", "is_owner": is_owner}


def test_a_demo_visitor_lists_and_reads_the_sample_documents(
    seeded: None, app_for: tuple[TestClient, RecordingLLM]
) -> None:
    client, _ = app_for
    client.post("/api/v1/demo/session")

    listed = client.get("/api/v1/demo/documents")
    history = client.get("/api/v1/demo/documents/01-company-history")
    missing = client.get("/api/v1/demo/documents/not-a-doc")

    assert listed.status_code == 200
    assert [document["slug"] for document in listed.json()] == [
        "01-company-history",
        "02-refund-policy",
        "03-q3-2026-planning",
        "04-barista-onboarding",
    ]
    assert history.json()["title"] == "Larkspur Coffee Roasters: Company history"
    assert "Amara Osei" in history.json()["content"]
    assert missing.status_code == 404


def test_the_sample_documents_are_only_for_the_demo(
    seeded: None, app_for: tuple[TestClient, RecordingLLM]
) -> None:
    client, _ = app_for

    signed_out = client.get("/api/v1/demo/documents")
    signed_in = SimpleNamespace(user_id=uuid4(), email="owner@example.com")
    client.app.dependency_overrides[get_optional_google_connection] = lambda: signed_in  # type: ignore[attr-defined]
    google = client.get("/api/v1/demo/documents/01-company-history")

    assert signed_out.status_code == 401
    assert google.status_code == 403


def test_demo_sources_link_to_the_reader(seeded: None, session: Session) -> None:
    urls = session.scalars(
        select(Document.web_url)
        .where(Document.user_id == demo_user_id(session))
        .order_by(Document.google_file_id)
    ).all()

    assert urls[0] == "/demo/documents/01-company-history"
    assert len(urls) == 4
