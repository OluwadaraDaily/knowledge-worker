"""Check an evaluation dataset against the synced documents while you curate it."""

import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import TextIO, get_args

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models.document import Document
from app.db.models.document_content import DocumentContent
from app.db.session import get_engine
from app.services.evaluation.datasets import (
    Category,
    EvaluationDatasetError,
    find_dataset_problems,
    load_evaluation_dataset,
)

MIN_QUESTIONS, MAX_QUESTIONS = 20, 50


def main(
    argv: list[str] | None = None,
    session_factory: Callable[[], Session] | None = None,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        stderr.write("Usage: python -m app.cli.check_eval_dataset <dataset.jsonl>\n")
        return 2
    try:
        dataset = load_evaluation_dataset(Path(args[0]))
    except EvaluationDatasetError as error:
        stderr.write(f"Invalid dataset: {error}\n")
        return 1

    file_ids = {source.google_file_id for q in dataset.questions for source in q.sources}
    try:
        with (session_factory or _default_session)() as session:
            contents = _load_contents(session, file_ids)
    except RuntimeError as error:
        stderr.write(f"Could not check the dataset: {error}\n")
        return 1
    except SQLAlchemyError:
        # Database errors can echo connection details, so report a generic cause only.
        stderr.write(
            "Could not check the dataset: the database is unavailable or not migrated. "
            "Start PostgreSQL and run the Alembic migrations.\n"
        )
        return 1

    counts = Counter(question.category for question in dataset.questions)
    lines = [
        f"{dataset.name}: {len(dataset.questions)} questions (sha256 {dataset.sha256[:12]})",
        "Categories: " + ", ".join(f"{name} {counts[name]}" for name in get_args(Category)),
    ]
    if not MIN_QUESTIONS <= len(dataset.questions) <= MAX_QUESTIONS:
        lines.append(f"Warning: aim for {MIN_QUESTIONS}-{MAX_QUESTIONS} questions.")
    problems = find_dataset_problems(dataset, contents)
    lines += [f"Problem: {problem}" for problem in problems] or ["No problems found."]
    stdout.write("\n".join(lines) + "\n")
    return 1 if problems else 0


def _load_contents(session: Session, file_ids: set[str]) -> dict[str, str]:
    rows = session.execute(
        select(Document.google_file_id, DocumentContent.content)
        .join(DocumentContent, DocumentContent.document_id == Document.id)
        .where(Document.google_file_id.in_(file_ids))
    )
    return {file_id: content for file_id, content in rows}


def _default_session() -> Session:
    return Session(get_engine())


if __name__ == "__main__":
    raise SystemExit(main())
