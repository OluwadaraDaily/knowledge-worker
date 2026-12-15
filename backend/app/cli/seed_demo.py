"""Store and index the fictional Larkspur sample docs for the demo user."""

import sys
from collections.abc import Callable
from typing import TextIO

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_embedding_provider
from app.core.config import get_settings
from app.db.session import get_engine
from app.services.demo.seeding import seed_demo
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.processing_plans import ProcessingPlanError


def main(
    session_factory: Callable[[], Session] | None = None,
    provider_factory: Callable[[], EmbeddingProvider] = get_embedding_provider,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    try:
        provider = provider_factory()
    except HTTPException:
        stderr.write("The embedding provider is not configured. Set OPENAI_API_KEY in .env.\n")
        return 1
    try:
        with (session_factory or _default_session)() as session:
            result = seed_demo(session, get_settings(), provider)
    except (FileNotFoundError, ProcessingPlanError, RuntimeError) as error:
        stderr.write(f"Could not seed the demo: {error}\n")
        return 1
    except SQLAlchemyError:
        # Database errors can echo connection details, so report a generic cause only.
        stderr.write(
            "Could not seed the demo: the database is unavailable or not migrated. "
            "Start PostgreSQL and run the Alembic migrations.\n"
        )
        return 1

    ready = result.documents - result.failed
    stdout.write(f"Demo docs under {result.plan_name}: {ready} of {result.documents} ready\n")
    if result.failed:
        stderr.write(f"{result.failed} demo docs failed to index (see the log)\n")
        return 1
    return 0


def _default_session() -> Session:
    return Session(get_engine())


if __name__ == "__main__":
    raise SystemExit(main())
