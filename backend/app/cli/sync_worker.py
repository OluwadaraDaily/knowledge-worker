"""Run the sync worker: process sync runs queued by the API until stopped (Ctrl+C)."""

import logging
import sys
from collections.abc import Callable
from typing import TextIO

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_embedding_provider
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_engine
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.synchronization.background import run_worker
from app.services.synchronization.run_lifecycle import fail_interrupted_sync_runs

logger = logging.getLogger("app.cli.sync_worker")


def main(
    session_factory: Callable[[], Session] | None = None,
    provider_factory: Callable[[], EmbeddingProvider] = get_embedding_provider,
    worker: Callable[..., None] = run_worker,
    stderr: TextIO = sys.stderr,
) -> int:
    settings = get_settings()
    configure_logging(settings.log_file)
    try:
        provider = provider_factory()
    except HTTPException:
        stderr.write("The embedding provider is not configured. Set OPENAI_API_KEY in .env.\n")
        return 1
    factory = session_factory or _default_session
    try:
        with factory() as session:
            interrupted = fail_interrupted_sync_runs(session)
    except SQLAlchemyError:
        # Database errors can echo connection details, so report a generic cause only.
        stderr.write(
            "The sync worker could not start: the database is unavailable or not migrated. "
            "Start PostgreSQL and run the Alembic migrations.\n"
        )
        return 1
    if interrupted:
        logger.warning("Marked %d interrupted sync runs as failed", interrupted)
    logger.info("Sync worker started; waiting for queued syncs")
    try:
        worker(factory, settings, provider)
    except KeyboardInterrupt:
        logger.info("Sync worker stopped")
    return 0


def _default_session() -> Session:
    return Session(get_engine())


if __name__ == "__main__":
    raise SystemExit(main())
