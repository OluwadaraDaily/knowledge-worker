"""Sync a list of Docs in order, prefetching ahead in parallel and stopping early when needed."""

import logging
from collections.abc import Iterator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Final

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.sync_run import SyncRun
from app.db.models.sync_run_failure import SyncRunFailure
from app.integrations.google.docs import GoogleDocsClient
from app.integrations.google.interfaces import GoogleDriveFile
from app.services.auth.credentials import get_valid_google_access_token
from app.services.document_processing.chunking import FixedTokenChunker, HeadingAwareChunker
from app.services.document_processing.chunking import chunker_for as _chunker_for
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.processing_plans import get_active_processing_plan
from app.services.synchronization.document_sync import sync_document, unchanged_indexed_document
from app.services.synchronization.prefetch import PrefetchedDocument, prefetch_document

RATE_LIMIT_MESSAGE: Final = (
    "Sync paused because too many requests were sent. Sync again in a few minutes to finish "
    "the rest."
)
OUT_OF_CREDIT_MESSAGE: Final = (
    "Sync stopped: the OpenAI account has no remaining credit. Add credit or raise the "
    "spending limit, then sync again."
)
# Reason codes that stop a sync early, because every later document would fail the same way.
STOP_MESSAGES: Final = {
    "rate_limit": RATE_LIMIT_MESSAGE,
    "embedding_rate_limit": RATE_LIMIT_MESSAGE,
    "embedding_quota": OUT_OF_CREDIT_MESSAGE,
}

logger = logging.getLogger(__name__)


def process_documents(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
    run: SyncRun,
    files: Sequence[GoogleDriveFile],
    selected_folders: Sequence[IndexedFolder],
    root_id: str | None = None,
) -> str | None:
    """Ingest and index each file, committing run counters after every document.

    Stops at the first failure listed in STOP_MESSAGES (a rate limit or no OpenAI credit)
    and returns its message: every later document would fail the same way. None otherwise.
    """
    processing_plan = get_active_processing_plan(session)
    chunker = _chunker_for(processing_plan.chunking_method)
    # My Drive's label is not a topic, so it is left out of the names used to classify.
    folder_names = {
        folder.google_folder_id: folder.name
        for folder in selected_folders
        if folder.google_folder_id != root_id
    }
    workers = settings.sync_concurrency
    with ThreadPoolExecutor(max_workers=workers) as executor:
        prefetches = _prefetches(
            session, settings, connection, provider, chunker, processing_plan, files, executor
        )
        try:
            return _process_in_order(
                session,
                settings,
                connection,
                provider,
                run,
                files,
                folder_names,
                processing_plan,
                chunker,
                prefetches,
            )
        finally:
            # After an early stop, downloads not yet started are dropped.
            executor.shutdown(wait=True, cancel_futures=True)


def _prefetches(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
    chunker: FixedTokenChunker | HeadingAwareChunker,
    processing_plan: ProcessingPlan,
    files: Sequence[GoogleDriveFile],
    executor: ThreadPoolExecutor,
) -> Iterator[Future[PrefetchedDocument] | None]:
    """Yield, per file in order, its prefetch future (None for unchanged Docs).

    Keeps at most twice the worker count of downloads ahead of the sync loop, so memory
    stays bounded and an early stop wastes little work.
    """
    if settings.sync_concurrency <= 1:
        yield from (None for _file in files)
        return
    docs_client = GoogleDocsClient()
    # Unchanged Docs are skipped by the loop; prefetching them would pay for embeddings.
    needed = [
        file
        for file in files
        if unchanged_indexed_document(session, connection.user_id, file, processing_plan) is None
    ]
    ahead: dict[str, Future[PrefetchedDocument]] = {}
    queue = iter(needed)

    def submit_next() -> None:
        file = next(queue, None)
        if file is None:
            return
        try:
            # On this thread: the token refresh may write to the database.
            token = get_valid_google_access_token(session, settings, connection)
        except Exception:
            logger.warning("Could not get a Google token for prefetching; continuing one by one")
            return
        ahead[file.id] = executor.submit(
            prefetch_document, docs_client, provider, chunker, token, file.id
        )

    for _slot in range(2 * settings.sync_concurrency):
        submit_next()
    for file in files:
        future = ahead.pop(file.id, None)
        if future is not None:
            submit_next()
        yield future


def _process_in_order(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    provider: EmbeddingProvider,
    run: SyncRun,
    files: Sequence[GoogleDriveFile],
    folder_names: dict[str, str],
    processing_plan: ProcessingPlan,
    chunker: FixedTokenChunker | HeadingAwareChunker,
    prefetches: Iterator[Future[PrefetchedDocument] | None],
) -> str | None:
    for index, (drive_file, future) in enumerate(zip(files, prefetches, strict=True)):
        prefetched = None
        if future is not None:
            try:
                prefetched = future.result()
            except Exception as error:
                # The normal path below repeats the calls and reports the failure properly.
                logger.info(
                    "Prefetch of document %s failed (%s); retrying in order",
                    drive_file.id,
                    type(error).__name__,
                )
        result = sync_document(
            session,
            settings,
            connection,
            drive_file,
            folder_names,
            processing_plan,
            chunker,
            provider,
            prefetched,
        )
        if result.ingested:
            run.documents_ingested += 1
        if result.status == "indexed":
            run.documents_indexed += 1
        elif result.status == "skipped":
            run.documents_skipped += 1
        else:
            run.documents_failed += 1
            session.add(
                SyncRunFailure(
                    sync_run_id=run.id,
                    google_file_id=drive_file.id,
                    title=drive_file.name,
                    web_url=drive_file.web_url,
                    stage=result.stage or "ingestion",
                    reason=result.reason or "unexpected",
                )
            )
        session.commit()
        if result.reason in STOP_MESSAGES:
            logger.warning(
                "Sync run %s stopped early: %s; %d documents left for the next sync",
                run.id,
                result.reason,
                len(files) - index - 1,
            )
            return STOP_MESSAGES[result.reason]
    return None
