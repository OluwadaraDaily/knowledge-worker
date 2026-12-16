import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_optional_embedding_provider
from app.api.dependencies.generation import get_llm_provider
from app.api.dependencies.google import get_optional_google_connection
from app.core.config import get_settings
from app.db.models.conversation import Conversation
from app.db.models.user import User
from app.db.session import get_session
from app.main import create_app
from app.services.conversations.store import (
    DEMO_CHATS_KEPT_FOR,
    MAX_CONVERSATIONS,
    Owner,
    list_conversations,
    start_conversation,
)
from app.services.demo.seeding import seed_demo
from app.services.generation import LLMMessage
from tests.db.test_demo_seed import SETTINGS, CountingProvider

MakeClient = Callable[..., TestClient]


class AnsweringLLM:
    model = "test-llm"
    fail = False

    def __init__(self) -> None:
        self.answered: list[str] = []

    def complete(self, messages: tuple[LLMMessage, ...]) -> str:
        if self.fail:
            raise RuntimeError("model down")
        if messages[0].content.startswith("You rewrite"):
            return json.dumps({"question": "When was Larkspur founded?"})
        self.answered.append(messages[-1].content)
        return json.dumps({"answer": "Larkspur was founded in 2015.", "citations": []})


@pytest.fixture
def llm() -> AnsweringLLM:
    return AnsweringLLM()


@pytest.fixture
def make_client(
    session: Session, monkeypatch: pytest.MonkeyPatch, llm: AnsweringLLM
) -> Iterator[MakeClient]:
    """A client per visitor: a demo visitor with their own cookie, or a Google account."""
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    seed_demo(session, SETTINGS, CountingProvider())
    clients: list[TestClient] = []

    def make(google_user: User | None = None) -> TestClient:
        app = create_app()
        app.dependency_overrides[get_session] = lambda: session
        app.dependency_overrides[get_llm_provider] = lambda: llm
        app.dependency_overrides[get_optional_embedding_provider] = CountingProvider
        if google_user is not None:
            signed_in = SimpleNamespace(user_id=google_user.id, email=google_user.email)
            app.dependency_overrides[get_optional_google_connection] = lambda: signed_in
        client = TestClient(app)
        if google_user is None:
            client.post("/api/v1/demo/session")
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.close()
    get_settings.cache_clear()


def _ask(client: TestClient, question: str, conversation_id: str | None = None) -> dict[str, Any]:
    plan = client.get("/api/v1/search/processing-plans/active").json()["id"]
    body = {"question": question, "processing_plan_id": plan}
    if conversation_id:
        body["conversation_id"] = conversation_id
    response = client.post("/api/v1/chat", json=body)
    assert response.status_code == 200, response.text
    return cast(dict[str, Any], response.json())


def test_a_chat_is_saved_and_reopens_with_its_turns(make_client: MakeClient) -> None:
    visitor = make_client()

    first = _ask(visitor, "Who founded Larkspur?")
    second = _ask(visitor, "And when?", first["conversation_id"])

    assert second["conversation_id"] == first["conversation_id"]
    listed = visitor.get("/api/v1/conversations").json()
    assert [chat["title"] for chat in listed] == ["Who founded Larkspur?"]
    opened = visitor.get(f"/api/v1/conversations/{first['conversation_id']}").json()
    assert [turn["question"] for turn in opened["turns"]] == ["Who founded Larkspur?", "And when?"]
    saved = opened["turns"][0]["answer"]
    assert {key: saved[key] for key in ("status", "answer", "sources", "citations")} == {
        key: first[key] for key in ("status", "answer", "sources", "citations")
    }


def test_chats_stay_with_their_owner(make_client: MakeClient, session: Session) -> None:
    visitor = make_client()
    chat_id = _ask(visitor, "Who founded Larkspur?")["conversation_id"]
    other_visitor = make_client()
    account = User(email="someone@example.com")
    session.add(account)
    session.commit()
    google = make_client(account)

    for stranger in (other_visitor, google):
        assert stranger.get("/api/v1/conversations").json() == []
        assert stranger.get(f"/api/v1/conversations/{chat_id}").status_code == 404
    plan = other_visitor.get("/api/v1/search/processing-plans/active").json()["id"]
    hijack = other_visitor.post(
        "/api/v1/chat",
        json={"question": "Mine now?", "processing_plan_id": plan, "conversation_id": chat_id},
    )
    assert hijack.status_code == 404
    assert len(visitor.get(f"/api/v1/conversations/{chat_id}").json()["turns"]) == 1


def test_a_failed_answer_saves_nothing(
    make_client: MakeClient, llm: AnsweringLLM, session: Session
) -> None:
    visitor = make_client()
    llm.fail = True
    plan = visitor.get("/api/v1/search/processing-plans/active").json()["id"]

    response = visitor.post(
        "/api/v1/chat", json={"question": "Who founded Larkspur?", "processing_plan_id": plan}
    )

    assert response.status_code == 503
    assert session.scalar(select(func.count(Conversation.id))) == 0


def test_only_the_most_recent_chats_are_kept(session: Session) -> None:
    user = User(email="keeper@example.com")
    session.add(user)
    session.commit()
    owner = Owner(user_id=user.id)
    first = start_conversation(session, owner, "Chat 0")
    for number in range(1, MAX_CONVERSATIONS + 1):
        start_conversation(session, owner, f"Chat {number}")

    titles = [chat.title for chat in list_conversations(session, owner)]

    assert len(titles) == MAX_CONVERSATIONS
    assert titles[0] == f"Chat {MAX_CONVERSATIONS}"
    assert first.title not in titles


def test_a_new_chat_clears_demo_chats_left_for_a_day(session: Session) -> None:
    demo = User(email="demo-owner@example.com")
    account = User(email="account@example.com")
    session.add_all([demo, account])
    session.commit()
    stale = start_conversation(session, Owner(demo.id, "expired-session"), "Old demo chat")
    recent = start_conversation(session, Owner(demo.id, "other-session"), "Recent demo chat")
    old_account_chat = start_conversation(session, Owner(account.id), "Old account chat")
    long_ago = datetime.now(UTC) - DEMO_CHATS_KEPT_FOR * 2
    stale.updated_at = long_ago
    old_account_chat.updated_at = long_ago
    session.commit()

    start_conversation(session, Owner(demo.id, "new-session"), "New demo chat")

    titles = set(session.scalars(select(Conversation.title)))
    assert "Old demo chat" not in titles
    assert {recent.title, "Old account chat", "New demo chat"} <= titles


def test_a_follow_up_is_searched_with_the_chat_context(
    make_client: MakeClient, llm: AnsweringLLM
) -> None:
    visitor = make_client()

    first = _ask(visitor, "Who founded Larkspur?")
    follow_up = _ask(visitor, "And when?", first["conversation_id"])

    assert first["standalone_question"] is None
    assert follow_up["standalone_question"] == "When was Larkspur founded?"
    assert "When was Larkspur founded?" in llm.answered[-1]
    opened = visitor.get(f"/api/v1/conversations/{first['conversation_id']}").json()
    assert [turn["question"] for turn in opened["turns"]] == ["Who founded Larkspur?", "And when?"]
