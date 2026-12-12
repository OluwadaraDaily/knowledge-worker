"""Run a sync after the API request that created it returns."""

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.db.session import get_engine
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.synchronization.incremental_sync import run_sync

logger = logging.getLogger(__name__)


def run_sync_in_background(run_id: UUID, connection_id: UUID, provider: EmbeddingProvider) -> None:
    """Process a created run with its own session; the request's session is closed."""
    with Session(get_engine()) as session:
        run = session.get(SyncRun, run_id)
        connection = session.get(GoogleConnection, connection_id)
        if run is None or connection is None:
            logger.error("Sync run %s could not start: run or connection is missing", run_id)
            return
        run_sync(session, get_settings(), connection, provider, run)
