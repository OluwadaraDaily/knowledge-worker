import json
import logging
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.dependencies.embeddings import get_optional_embedding_provider
from app.api.dependencies.generation import get_llm_provider
from app.api.dependencies.google import get_optional_google_connection
from app.api.dependencies.reranking import get_optional_reranker
from app.api.dependencies.viewer import (
    LIMIT_MESSAGES,
    Viewer,
    get_demo_chat_limiter,
    require_viewer,
)
from app.api.routes import chat as chat_module
from app.db.models.chunking_method import ChunkingMethod
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.google_connection import GoogleConnection
from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_session
from app.integrations.openai.client import OpenAIError
from app.main import create_app
from app.services.retrieval import question_retrieval
from app.services.retrieval.retrieval_results import NormalizedRetrievalResult


class SavedChats:
    """Records what the chat route saves, in place of the database store."""

    def __init__(self) -> None:
        self.conversation = SimpleNamespace(id=uuid4())
        self.turns: list[tuple[str, dict[str, object]]] = []

    def start(self, *_args: object) -> SimpleNamespace:
        return self.conversation

    def add(
        self, _session: object, _chat: object, question: str, answer: dict[str, object]
    ) -> None:
        self.turns.append((question, answer))


@pytest.fixture(autouse=True)
def saved_chats(monkeypatch: pytest.MonkeyPatch) -> SavedChats:
    # These tests use a fake session; saving is covered against Postgres in tests/db.
    saved = SavedChats()
    monkeypatch.setattr(chat_module, "start_conversation", saved.start)
    monkeypatch.setattr(chat_module, "add_turn", saved.add)
    return saved


class ChatSession:
    def __init__(self, processing_plan: ProcessingPlan) -> None:
        self.processing_plan = processing_plan

    def scalar(self, _statement: object) -> ProcessingPlan:
        return self.processing_plan


class EmbeddingProvider:
    model = "test-model"
    dimensions = 2

    def embed(self, _texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        return ((1.0, 0.0),)


class LLMProvider:
    model = "test-llm"

    def __init__(self, response: str) -> None:
        self.response = response

    def complete(self, _messages: object) -> str:
        return self.response


class OutOfCreditLLMProvider:
    model = "test-llm"

    def complete(self, _messages: object) -> str:
        raise OpenAIError("OpenAI account has no remaining credit", kind="quota")


class FailingLLMProvider:
    model = "test-llm"

    def complete(self, _messages: object) -> str:
        raise RuntimeError("provider secret")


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


def _app(
    config: ProcessingPlan,
    connection: GoogleConnection,
    llm_response: str,
) -> FastAPI:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: ChatSession(config)
    app.dependency_overrides[get_optional_google_connection] = lambda: connection
    app.dependency_overrides[get_optional_embedding_provider] = EmbeddingProvider
    app.dependency_overrides[get_llm_provider] = lambda: LLMProvider(llm_response)
    return app


def _result(chunk_id: UUID, document_id: UUID) -> NormalizedRetrievalResult:
    return NormalizedRetrievalResult(
        strategy="hybrid",
        chunk_id=chunk_id,
        document_id=document_id,
        document_title="Research",
        web_url="https://docs.google.com/document/d/example",
        heading="Findings",
        content="The study found a measurable improvement.",
        chunk_number=0,
        score=0.5,
        vector_rank=1,
        keyword_rank=1,
    )


def test_chat_returns_grounded_answer_with_retrieval_and_sources(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, saved_chats: SavedChats
) -> None:
    config = _config()
    connection = _connection()
    chunk_id, document_id = uuid4(), uuid4()
    result = _result(chunk_id, document_id)
    response = json.dumps(
        {
            "answer": "The study found an improvement.",
            "citations": [
                {"claim": "The study found an improvement.", "source_ids": [str(chunk_id)]}
            ],
        }
    )
    monkeypatch.setattr(question_retrieval, "search_hybrid", lambda *_args, **_kwargs: (result,))
    app = _app(config, connection, response)
    try:
        with TestClient(app) as client, caplog.at_level(logging.INFO, logger="app"):
            result_response = client.post(
                "/api/v1/chat",
                json={"question": "What did the study find?", "processing_plan_id": str(config.id)},
            )
    finally:
        app.dependency_overrides.clear()

    assert result_response.status_code == 200
    request_id = result_response.headers["X-Request-ID"]
    request_lines = [r for r in caplog.records if r.__dict__.get("request_id") == request_id]
    messages = [record.getMessage() for record in request_lines]
    assert messages[0] == "Routed to hybrid search"
    assert messages[1].startswith("Retrieved 1 results with hybrid search in ")
    assert messages[2].startswith("Answer status=answered with 1 citations from 1 sources in ")
    assert messages[3].startswith("POST /api/v1/chat -> 200 in ")
    # The user asked for questions never to be logged.
    assert "study find" not in caplog.text
    payload = result_response.json()
    assert payload["status"] == "answered"
    assert payload["strategy"] == "hybrid"
    assert payload["conversation_id"] == str(saved_chats.conversation.id)
    [(saved_question, saved_answer)] = saved_chats.turns
    assert saved_question == "What did the study find?"
    assert saved_answer["answer"] == "The study found an improvement."
    assert "retrieval" not in saved_answer
    assert payload["retrieval"][0]["chunk_id"] == str(chunk_id)
    assert payload["citations"][0]["sources"][0]["document_id"] == str(document_id)
    assert payload["citations"][0]["sources"][0]["document_title"] == "Research"
    assert payload["citations"][0]["sources"][0]["section"] == "Findings"
    assert payload["citations"][0]["sources"][0]["web_url"] == result.web_url


def test_chat_searches_with_the_configured_reranker(
    monkeypatch: pytest.MonkeyPatch, saved_chats: SavedChats
) -> None:
    config = _config()
    reranker = object()
    seen: list[object] = []

    def search(*_args: object, **kwargs: object) -> tuple[NormalizedRetrievalResult, ...]:
        seen.append(kwargs["reranker"])
        return ()

    monkeypatch.setattr(question_retrieval, "search_hybrid", search)
    app = _app(config, _connection(), json.dumps({"answer": "", "citations": []}))
    app.dependency_overrides[get_optional_reranker] = lambda: reranker
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/chat",
                json={"question": "What did the study find?", "processing_plan_id": str(config.id)},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert seen == [reranker]


def test_chat_returns_insufficient_evidence_without_retrieval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _config()
    connection = _connection()
    monkeypatch.setattr(question_retrieval, "search_hybrid", lambda *_args, **_kwargs: ())
    app = _app(config, connection, json.dumps({"answer": "", "citations": []}))
    try:
        with TestClient(app) as client:
            result_response = client.post(
                "/api/v1/chat",
                json={"question": "What is missing?", "processing_plan_id": str(config.id)},
            )
    finally:
        app.dependency_overrides.clear()

    assert result_response.status_code == 200
    assert result_response.json()["status"] == "insufficient_evidence"
    assert result_response.json()["citations"] == []


def test_chat_reports_llm_provider_failure_as_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _config()
    connection = _connection()
    chunk_id, document_id = uuid4(), uuid4()
    result = _result(chunk_id, document_id)
    monkeypatch.setattr(question_retrieval, "search_hybrid", lambda *_args, **_kwargs: (result,))
    app = _app(config, connection, json.dumps({"answer": "answer", "citations": []}))
    app.dependency_overrides[get_llm_provider] = FailingLLMProvider
    try:
        with TestClient(app) as client:
            result_response = client.post(
                "/api/v1/chat",
                json={"question": "What did the study find?", "processing_plan_id": str(config.id)},
            )
    finally:
        app.dependency_overrides.clear()

    # A provider outage must not look like "your documents lack this information".
    assert result_response.status_code == 503
    assert result_response.json() == {"detail": "Chat service is temporarily unavailable"}
    assert "provider secret" not in result_response.text


def test_chat_says_when_the_openai_account_is_out_of_credit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _config()
    result = _result(uuid4(), uuid4())
    monkeypatch.setattr(question_retrieval, "search_hybrid", lambda *_args, **_kwargs: (result,))
    app = _app(config, _connection(), "{}")
    app.dependency_overrides[get_llm_provider] = OutOfCreditLLMProvider
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/chat",
                json={"question": "What did the study find?", "processing_plan_id": str(config.id)},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"detail": chat_module.OUT_OF_CREDIT_DETAIL}


@pytest.mark.parametrize(
    "payload",
    [
        {"question": "   ", "processing_plan_id": str(uuid4())},
        {"question": "valid", "processing_plan_id": str(uuid4()), "top_k": 0},
        {"question": "valid", "processing_plan_id": str(uuid4()), "top_k": 101},
    ],
)
def test_chat_validates_question_and_top_k(payload: dict[str, object]) -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: object()
    signed_in = SimpleNamespace(user_id=uuid4())
    app.dependency_overrides[get_optional_google_connection] = lambda: signed_in
    app.dependency_overrides[get_optional_embedding_provider] = lambda: None
    app.dependency_overrides[get_llm_provider] = lambda: LLMProvider("{}")
    try:
        with TestClient(app) as client:
            result_response = client.post("/api/v1/chat", json=payload)
    finally:
        app.dependency_overrides.clear()

    assert result_response.status_code == 422


def test_chat_reports_missing_processing_plan() -> None:
    connection = _connection()
    app = _app(_config(), connection, json.dumps({"answer": "answer", "citations": []}))
    app.dependency_overrides[get_session] = lambda: type(
        "MissingConfigSession", (), {"scalar": lambda _self, _statement: None}
    )()
    missing_id = uuid4()
    try:
        with TestClient(app) as client:
            result_response = client.post(
                "/api/v1/chat",
                json={"question": "Question", "processing_plan_id": str(missing_id)},
            )
    finally:
        app.dependency_overrides.clear()

    assert result_response.status_code == 404
    assert result_response.json() == {"detail": "Processing plan was not found"}


def test_chat_hides_retrieval_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config()
    connection = _connection()
    monkeypatch.setattr(
        question_retrieval,
        "search_hybrid",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("provider response contains a secret")
        ),
    )
    app = _app(config, connection, json.dumps({"answer": "answer", "citations": []}))
    try:
        with TestClient(app) as client:
            result_response = client.post(
                "/api/v1/chat",
                json={"question": "Question", "processing_plan_id": str(config.id)},
            )
    finally:
        app.dependency_overrides.clear()

    assert result_response.status_code == 503
    assert result_response.json() == {"detail": "Chat service is temporarily unavailable"}
    assert "provider response contains a secret" not in result_response.text


def test_chat_says_when_text_questions_need_an_embedding_provider() -> None:
    config = _config()
    app = _app(config, _connection(), json.dumps({"answer": "answer", "citations": []}))
    app.dependency_overrides[get_optional_embedding_provider] = lambda: None
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/chat",
                json={"question": "Question", "processing_plan_id": str(config.id)},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"detail": "Embedding provider is not configured"}


class OneChatLimiter:
    def __init__(self) -> None:
        self.taken = 0

    def take(self, _session: object, _address: str) -> str | None:
        self.taken += 1
        return None if self.taken == 1 else "address"


@pytest.mark.parametrize(("demo", "second_status"), [(True, 429), (False, 404)])
def test_only_demo_chats_are_capped(demo: bool, second_status: int) -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: type(
        "MissingConfigSession", (), {"scalar": lambda _self, _statement: None}
    )()
    app.dependency_overrides[require_viewer] = lambda: Viewer(user_id=uuid4(), demo=demo)
    limiter = OneChatLimiter()
    app.dependency_overrides[get_demo_chat_limiter] = lambda: limiter
    app.dependency_overrides[get_optional_embedding_provider] = lambda: None
    app.dependency_overrides[get_llm_provider] = lambda: LLMProvider("{}")
    request = {"question": "Who founded Larkspur?", "processing_plan_id": str(uuid4())}
    try:
        with TestClient(app) as client:
            first = client.post("/api/v1/chat", json=request)
            second = client.post("/api/v1/chat", json=request)
    finally:
        app.dependency_overrides.clear()

    assert first.status_code == 404
    assert second.status_code == second_status
    if demo:
        assert second.json()["detail"] == LIMIT_MESSAGES["address"]


def test_a_demo_chat_is_refused_when_its_count_cannot_be_saved() -> None:
    class BrokenLimiter:
        def take(self, _session: object, _address: str) -> str | None:
            raise OperationalError("insert", {}, Exception("database down"))

    app = create_app()
    app.dependency_overrides[get_session] = lambda: object()
    app.dependency_overrides[require_viewer] = lambda: Viewer(user_id=uuid4(), demo=True)
    app.dependency_overrides[get_demo_chat_limiter] = BrokenLimiter
    app.dependency_overrides[get_llm_provider] = lambda: LLMProvider("{}")
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/chat",
                json={"question": "Who founded Larkspur?", "processing_plan_id": str(uuid4())},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert "database down" not in response.text
