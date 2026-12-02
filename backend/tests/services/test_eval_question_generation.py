import io
import json
import re
from contextlib import nullcontext
from pathlib import Path
from typing import cast

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.cli import generate_eval_questions
from app.integrations.openai.client import OpenAIError
from app.services.evaluation.datasets import load_evaluation_dataset
from app.services.evaluation.question_generation import SourceDocument, generate_questions
from app.services.generation import LLMMessage, LLMProvider

LONG = "Avery founded the choir in 2015. " * 10
LONGER = "The retreat moved to Ibadan in March 2019. " * 10


def _draft(**overrides: object) -> dict[str, object]:
    return {
        "question": "When was the choir founded?",
        "reference_answer": "In 2015.",
        "category": "temporal",
        "keywords": ["2015"],
        **overrides,
    }


class FakeProvider:
    model = "fake"

    def __init__(self, replies: dict[str, object | Exception] | None = None) -> None:
        self.replies = replies or {}
        self.requests: list[tuple[str, int]] = []

    def complete(self, messages: tuple[LLMMessage, ...]) -> str:
        prompt = messages[1].content
        wanted = int(re.search(r"Write (\d+) questions", prompt).group(1))  # type: ignore[union-attr]
        title = re.search(r"Title: (.+)", prompt).group(1)  # type: ignore[union-attr]
        self.requests.append((title, wanted))
        reply = self.replies.get(title)
        if isinstance(reply, Exception):
            raise reply
        if reply is not None:
            return reply if isinstance(reply, str) else json.dumps(reply)
        keyword = "2019" if title == "longer" else "2015"
        return json.dumps({"questions": [_draft(keywords=[keyword])] * wanted})


DOCS = [
    SourceDocument("doc-1", "long", LONG),
    SourceDocument("doc-2", "longer", LONGER),
    SourceDocument("doc-3", "tiny", "Too short."),
]


def test_spreads_questions_over_documents_longest_first_and_skips_short_ones() -> None:
    provider = FakeProvider()

    result = generate_questions(cast(LLMProvider, provider), DOCS, 5)

    assert provider.requests == [("longer", 3), ("long", 2)]
    assert [q.id for q in result.questions] == ["gen-01", "gen-02", "gen-03", "gen-04", "gen-05"]
    assert [q.sources[0].google_file_id for q in result.questions] == ["doc-2"] * 3 + ["doc-1"] * 2
    assert (result.rejected, result.failed_documents) == (0, 0)


def test_uses_one_question_per_document_when_there_are_more_documents() -> None:
    provider = FakeProvider()

    generate_questions(cast(LLMProvider, provider), DOCS, 1)

    assert provider.requests == [("longer", 1)]


def test_rejects_drafts_that_fail_the_schema_or_the_keyword_check() -> None:
    drafts = [
        _draft(keywords=["Avery founded"]),  # kept: exact text
        _draft(keywords=["Avery started"]),  # invented wording
        _draft(category="spanning"),  # still valid category in the schema
        _draft(question=""),
        _draft(keywords=[]),
        "not an object",
        _draft(keywords=["Avery", "founded", "choir", "2015"]),  # too many to share a chunk
        _draft(question="When was the choir founded, according to the document?"),
        _draft(question="What does This Devotional say about the choir?"),
        _draft(question="When did Avery's documentary on the choir start?"),  # kept
    ]
    provider = FakeProvider({"long": {"questions": drafts}})

    result = generate_questions(cast(LLMProvider, provider), [DOCS[0]], 10)

    assert [q.sources[0].keywords for q in result.questions] == [
        ("Avery founded",),
        ("2015",),
        ("2015",),
    ]
    assert result.rejected == 7


@pytest.mark.parametrize(
    "reply",
    [OpenAIError("rate limited", kind="rate_limit"), "not json", {"answers": []}, ["a"]],
)
def test_counts_a_failed_document_and_continues(reply: object) -> None:
    provider = FakeProvider({"longer": reply})

    result = generate_questions(cast(LLMProvider, provider), DOCS, 2)

    assert result.failed_documents == 1
    assert [q.sources[0].google_file_id for q in result.questions] == ["doc-1"]


def _run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    provider: FakeProvider | Exception | None = None,
    documents: list[SourceDocument] | Exception = DOCS,
) -> tuple[int, str, str]:
    def load_documents(_session: Session) -> list[SourceDocument]:
        if isinstance(documents, Exception):
            raise documents
        return documents

    def provider_factory() -> LLMProvider:
        if isinstance(provider, Exception):
            raise provider
        return cast(LLMProvider, provider or FakeProvider())

    monkeypatch.setattr(generate_eval_questions, "_load_documents", load_documents)
    stdout, stderr = io.StringIO(), io.StringIO()
    exit_code = generate_eval_questions.main(
        args, lambda: cast(Session, nullcontext()), provider_factory, stdout, stderr
    )
    return exit_code, stdout.getvalue(), stderr.getvalue()


def test_command_writes_a_dataset_that_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "generated.jsonl"

    exit_code, stdout, stderr = _run(tmp_path, monkeypatch, [str(output), "20"])

    assert exit_code == 0
    assert "Kept 20 of 20 questions; rejected 0 drafts; 0 documents failed." in stdout
    assert len(load_evaluation_dataset(output).questions) == 20
    assert stderr == ""


@pytest.mark.parametrize("args", [[], ["a.jsonl", "x"], ["a.jsonl", "19"], ["a.jsonl", "51"]])
def test_command_rejects_bad_arguments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    exit_code, _, stderr = _run(tmp_path, monkeypatch, args)

    assert exit_code == 2
    assert stderr


def test_command_never_overwrites_an_existing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "my-docs.jsonl"
    output.write_text("curated\n", encoding="utf-8")

    exit_code, _, stderr = _run(tmp_path, monkeypatch, [str(output)])

    assert exit_code == 1
    assert "already exists" in stderr
    assert output.read_text(encoding="utf-8") == "curated\n"


def test_command_reports_a_missing_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = HTTPException(status_code=503, detail="LLM provider is not configured")

    exit_code, _, stderr = _run(tmp_path, monkeypatch, [str(tmp_path / "g.jsonl")], error)

    assert exit_code == 1
    assert "OPENAI_API_KEY" in stderr


def test_command_reports_database_failures_without_details(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = OperationalError("SELECT", {}, Exception("password=hunter2"))
    output = tmp_path / "g.jsonl"

    exit_code, _, stderr = _run(tmp_path, monkeypatch, [str(output)], documents=failure)

    assert exit_code == 1
    assert "database is unavailable" in stderr
    assert "hunter2" not in stderr
    assert not output.exists()


def test_command_writes_nothing_when_every_document_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider({"long": "x", "longer": "x"})
    output = tmp_path / "g.jsonl"

    exit_code, _, stderr = _run(tmp_path, monkeypatch, [str(output)], provider)

    assert exit_code == 1
    assert "2 documents failed" in stderr
    assert not output.exists()
