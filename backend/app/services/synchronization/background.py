"""The sync worker loop: claim queued sync runs and process them outside the API process."""

import logging
import time
from collections.abc import Callable
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.synchronization.incremental_sync import run_sync
from app.services.synchronization.run_lifecycle import claim_next_sync_run, fail_claimed_sync_run

logger = logging.getLogger(__name__)


def process_next_sync_run(
    session: Session,
    settings: Settings,
    provider: EmbeddingProvider,
    on_claim: Callable[[UUID], None] = lambda _run_id: None,
) -> bool:
    """Run the oldest queued sync; False when there was nothing to do."""
    run = claim_next_sync_run(session)
    if run is None:
        return False
    on_claim(run.id)
    connection = session.get(GoogleConnection, run.google_connection_id)
    if connection is None:  # unreachable: deleting a connection deletes its runs
        raise RuntimeError("The claimed sync run has no Google connection")
    run_sync(session, settings, connection, provider, run)
    return True


def run_worker(
    session_factory: Callable[[], Session],
    settings: Settings,
    provider: EmbeddingProvider,
    *,
    poll_seconds: float = 2.0,
    should_stop: Callable[[], bool] = lambda: False,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Process queued runs one at a time, waiting poll_seconds whenever the queue is empty."""
    while not should_stop():
        claimed: list[UUID] = []
        try:
            with session_factory() as session:
                worked = process_next_sync_run(session, settings, provider, claimed.append)
        except SQLAlchemyError as error:
            # Database errors can echo connection details, so log the type only.
            logger.warning("Sync worker could not reach the database: %s", type(error).__name__)
            worked = False
        except Exception:
            # run_sync records its own failures; this keeps the worker alive for the next run.
            logger.exception("Sync worker hit an unexpected error")
            worked = False
        if claimed:
            _release(session_factory, claimed[0])
        if not worked:
            sleep(poll_seconds)


def _release(session_factory: Callable[[], Session], run_id: UUID) -> None:
    """Fail a claimed run an error left running, so the user can sync again; a no-op after
    run_sync finished it. A fresh session, because the error may have broken the last one."""
    try:
        with session_factory() as session:
            fail_claimed_sync_run(session, run_id)
    except SQLAlchemyError as error:
        # The next worker start fails it instead (fail_interrupted_sync_runs).
        logger.warning("Could not release sync run %s: %s", run_id, type(error).__name__)
