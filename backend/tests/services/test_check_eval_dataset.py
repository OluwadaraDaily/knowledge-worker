import io
import json
from contextlib import nullcontext
from pathlib import Path
from typing import cast

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.cli import check_eval_dataset

DOCUMENT = "The company was Founded in 2015 by Avery."


def _question(number: int, **overrides: object) -> str:
    return json.dumps(
        {
            "id": f"q-{number}",
            "question": "secret salary question",
            "reference_answer": "secret salary answer",
            "category": "direct_fact",
            "sources": [{"google_file_id": "doc-1", "keywords": ["founded", "2015"]}],
            **overrides,
        }
    )


def _run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    lines: list[str],
    contents: dict[str, str] | Exception,
) -> tuple[int, str, str]:
    path = tmp_path / "my-docs.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def load_contents(_session: Session, _file_ids: set[str]) -> dict[str, str]:
        if isinstance(contents, Exception):
            raise contents
        return contents

    monkeypatch.setattr(check_eval_dataset, "_load_contents", load_contents)
    stdout, stderr = io.StringIO(), io.StringIO()
    exit_code = check_eval_dataset.main(
        [str(path)], lambda: cast(Session, nullcontext()), stdout, stderr
    )
    return exit_code, stdout.getvalue(), stderr.getvalue()


def test_a_complete_dataset_passes_with_category_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = [_question(n) for n in range(19)] + [_question(19, category="temporal")]

    exit_code, stdout, stderr = _run(tmp_path, monkeypatch, lines, {"doc-1": DOCUMENT})

    assert exit_code == 0
    assert "my-docs: 20 questions" in stdout
    assert "direct_fact 19, temporal 1, spanning 0" in stdout
    assert "No problems found." in stdout
    assert "Warning" not in stdout
    assert stderr == ""


def test_reports_unsynced_sources_missing_keywords_and_a_small_dataset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = [
        _question(1, sources=[{"google_file_id": "doc-1", "keywords": ["2015", "Jordan"]}]),
        _question(2, sources=[{"google_file_id": "doc-9", "keywords": ["2015"]}]),
    ]

    exit_code, stdout, _ = _run(tmp_path, monkeypatch, lines, {"doc-1": DOCUMENT})

    assert exit_code == 1
    assert "Problem: q-1: source 1: keyword 2 is not in the document" in stdout
    assert "Problem: q-2: source 1 is not a synced document" in stdout
    assert "Warning: aim for 20-50 questions." in stdout
    for private in ("secret salary", "Jordan", "Avery", "doc-9"):
        assert private not in stdout


def test_an_invalid_dataset_fails_before_reading_the_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exit_code, stdout, stderr = _run(
        tmp_path, monkeypatch, ["{not json"], RuntimeError("must not be called")
    )

    assert exit_code == 1
    assert "Invalid dataset: my-docs.jsonl line 1: invalid JSON" in stderr
    assert stdout == ""


def test_database_failures_are_reported_without_details(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = OperationalError("SELECT", {}, Exception("password=hunter2"))

    exit_code, stdout, stderr = _run(tmp_path, monkeypatch, [_question(1)], failure)

    assert exit_code == 1
    assert "database is unavailable or not migrated" in stderr
    assert "hunter2" not in stderr
    assert stdout == ""


def test_a_missing_database_url_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = RuntimeError("DATABASE_URL is not configured")

    exit_code, _, stderr = _run(tmp_path, monkeypatch, [_question(1)], error)

    assert exit_code == 1
    assert "DATABASE_URL is not configured" in stderr


def test_requires_exactly_one_dataset_path() -> None:
    stderr = io.StringIO()

    assert check_eval_dataset.main([], stderr=stderr) == 2
    assert "Usage:" in stderr.getvalue()
