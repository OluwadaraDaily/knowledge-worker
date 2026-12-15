import io
from typing import cast
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.cli import seed_demo as command
from app.services.demo.seeding import DemoSeed
from app.services.document_processing.embeddings import EmbeddingProvider


class NullSession:
    def __enter__(self) -> "NullSession":
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def _run(monkeypatch: pytest.MonkeyPatch, outcome: object) -> tuple[int, str, str]:
    def fake_seed(*_args: object, **_kwargs: object) -> DemoSeed:
        if isinstance(outcome, Exception):
            raise outcome
        return cast(DemoSeed, outcome)

    monkeypatch.setattr(command, "seed_demo", fake_seed)
    stdout, stderr = io.StringIO(), io.StringIO()
    code = command.main(
        lambda: cast(Session, NullSession()),
        lambda: cast(EmbeddingProvider, object()),
        stdout,
        stderr,
    )
    return code, stdout.getvalue(), stderr.getvalue()


def test_reports_ready_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    code, out, _ = _run(monkeypatch, DemoSeed(uuid4(), "plan-a", documents=4, failed=0))

    assert code == 0
    assert out == "Demo docs under plan-a: 4 of 4 ready\n"


def test_fails_when_a_doc_did_not_index(monkeypatch: pytest.MonkeyPatch) -> None:
    code, out, err = _run(monkeypatch, DemoSeed(uuid4(), "plan-a", documents=4, failed=1))

    assert code == 1
    assert "3 of 4 ready" in out
    assert "1 demo docs failed" in err


def test_reports_database_failures_without_details(monkeypatch: pytest.MonkeyPatch) -> None:
    error = OperationalError("select", {}, Exception("password=secret host=db"))

    code, _, err = _run(monkeypatch, error)

    assert code == 1
    assert "database is unavailable" in err
    assert "secret" not in err


def test_needs_an_embedding_provider() -> None:
    def missing() -> EmbeddingProvider:
        raise HTTPException(status_code=503)

    stderr = io.StringIO()
    code = command.main(lambda: cast(Session, NullSession()), missing, io.StringIO(), stderr)

    assert code == 1
    assert "OPENAI_API_KEY" in stderr.getvalue()
