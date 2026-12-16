"""The sync worker loop: claim queued sync runs and process them outside the API process."""

import logging
import threading
import time
from collections.abc import Callable
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.synchronization.incremental_sync import run_sync
from app.services.synchronization.run_lifecycle import (
    SYNC_HEARTBEAT,
    claim_next_sync_run,
    extend_sync_lease,
    retry_sync_run_later,
)

logger = logging.getLogger(__name__)


def run_worker(
    session_factory: Callable[[], Session],
    settings: Settings,
    provider: EmbeddingProvider,
    *,
    poll_seconds: float = 2.0,
    heartbeat_seconds: float = SYNC_HEARTBEAT.total_seconds(),
    should_stop: Callable[[], bool] = lambda: False,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Process queued runs one at a time, waiting poll_seconds whenever the queue is empty."""
    while not should_stop():
        claimed: UUID | None = None
        stop_heartbeat = threading.Event()
        heartbeat: threading.Thread | None = None
        try:
            with session_factory() as session:
                run = claim_next_sync_run(session)
                if run is not None:
                    claimed = run.id
                    heartbeat = threading.Thread(
                        target=_heartbeat,
                        args=(session_factory, run.id, stop_heartbeat, heartbeat_seconds),
                        daemon=True,
                    )
                    heartbeat.start()
                    _process(session, settings, provider, run)
        except SQLAlchemyError as error:
            # Database errors can echo connection details, so log the type only.
            logger.warning("Sync worker could not reach the database: %s", type(error).__name__)
        except Exception:
            # run_sync records its own failures; this keeps the worker alive for the next run.
            logger.exception("Sync worker hit an unexpected error")
        finally:
            stop_heartbeat.set()
            if heartbeat is not None:
                # A renewal still in flight would overwrite the retry backoff set next.
                heartbeat.join()
        if claimed is not None:
            _retry_later(session_factory, claimed)
        else:
            sleep(poll_seconds)


def _process(
    session: Session, settings: Settings, provider: EmbeddingProvider, run: SyncRun
) -> None:
    connection = session.get(GoogleConnection, run.google_connection_id)
    if connection is None:  # unreachable: deleting a connection deletes its runs
        raise RuntimeError("The claimed sync run has no Google connection")
    run_sync(session, settings, connection, provider, run)


def _heartbeat(
    session_factory: Callable[[], Session], run_id: UUID, stop: threading.Event, every: float
) -> None:
    """Renew the run's lease until stopped; its own session, since sessions aren't thread-safe.

    shortcut: if the database is unreachable for a whole lease (2 min) while the sync itself
    keeps going, another worker may claim the run too. Fine for one worker; fence writes with
    the lease if several workers run against a flaky database.
    """
    while not stop.wait(every):
        try:
            with session_factory() as session:
                extend_sync_lease(session, run_id)
        except SQLAlchemyError as error:
            logger.warning("Could not renew sync run %s lease: %s", run_id, type(error).__name__)


def _retry_later(session_factory: Callable[[], Session], run_id: UUID) -> None:
    """Back off a claimed run an error left running; a no-op once run_sync finished it.
    A fresh session, because the error may have broken the last one."""
    try:
        with session_factory() as session:
            retry_sync_run_later(session, run_id)
    except SQLAlchemyError as error:
        # Its lease lapses on its own and the run is claimed again.
        logger.warning("Could not reschedule sync run %s: %s", run_id, type(error).__name__)
