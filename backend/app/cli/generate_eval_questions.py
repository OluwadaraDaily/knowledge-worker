"""Draft 20-50 evaluation questions from the synced documents for a person to review."""

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.generation import get_llm_provider
from app.cli.check_eval_dataset import MAX_QUESTIONS, MIN_QUESTIONS
from app.db.models.document import Document
from app.db.models.document_content import DocumentContent
from app.db.session import get_engine
from app.services.evaluation.question_generation import SourceDocument, generate_questions
from app.services.generation import LLMProvider

USAGE = "Usage: python -m app.cli.generate_eval_questions <output.jsonl> [count, default 30]\n"


def main(
    argv: list[str] | None = None,
    session_factory: Callable[[], Session] | None = None,
    provider_factory: Callable[[], LLMProvider] = get_llm_provider,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not 1 <= len(args) <= 2 or (len(args) == 2 and not args[1].isdigit()):
        stderr.write(USAGE)
        return 2
    output = Path(args[0])
    count = int(args[1]) if len(args) == 2 else 30
    if not MIN_QUESTIONS <= count <= MAX_QUESTIONS:
        stderr.write(f"count must be {MIN_QUESTIONS}-{MAX_QUESTIONS}\n")
        return 2
    if output.exists():
        # Never overwrite a dataset a person may have curated.
        stderr.write(f"{output} already exists; choose a new file name\n")
        return 1
    try:
        provider = provider_factory()
    except HTTPException:
        stderr.write("The LLM provider is not configured. Set OPENAI_API_KEY in .env.\n")
        return 1

    try:
        with (session_factory or _default_session)() as session:
            documents = _load_documents(session)
    except RuntimeError as error:
        stderr.write(f"Could not read the documents: {error}\n")
        return 1
    except SQLAlchemyError:
        # Database errors can echo connection details, so report a generic cause only.
        stderr.write(
            "Could not read the documents: the database is unavailable or not migrated. "
            "Start PostgreSQL and run the Alembic migrations.\n"
        )
        return 1

    result = generate_questions(provider, documents, count)
    summary = (
        f"Kept {len(result.questions)} of {count} questions; "
        f"rejected {result.rejected} drafts; {result.failed_documents} documents failed.\n"
    )
    if not result.questions:
        stderr.write(summary + "No questions to write.\n")
        return 1
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        "".join(
            json.dumps(question.model_dump(mode="json"), ensure_ascii=False) + "\n"
            for question in result.questions
        ),
        encoding="utf-8",
    )
    stdout.write(
        summary + f"Wrote {output}. Read each question and answer before you use the file.\n"
    )
    return 0


def _load_documents(session: Session) -> list[SourceDocument]:
    rows = session.execute(
        select(Document.google_file_id, Document.title, DocumentContent.content).join(
            DocumentContent, DocumentContent.document_id == Document.id
        )
    )
    return [SourceDocument(file_id, title, content) for file_id, title, content in rows]


def _default_session() -> Session:
    return Session(get_engine())


if __name__ == "__main__":
    raise SystemExit(main())
