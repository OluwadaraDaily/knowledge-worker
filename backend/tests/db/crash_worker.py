"""A real sync worker process with Google faked, for test_worker_crash.py to kill.

Run as `python -m tests.db.crash_worker <embed-log-path>` from backend/. It syncs against
the isolated test database; each Doc takes SECONDS_PER_DOC to "download", so the test can
kill it mid-sync. Every embedded chunk is logged as "<pid> <doc id>".
"""

import os
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_test_engine
from app.integrations.google.interfaces import GoogleDocsDocument, GoogleDriveFile
from app.services.google_drive.drive_documents import GoogleDriveDocumentsResult
from app.services.ingestion import document_ingestion
from app.services.synchronization import background, drive_scope, full_sync, run_lifecycle

DOC_IDS = tuple(f"crash-doc-{number}" for number in range(6))
SECONDS_PER_DOC = 0.4
LEASE = timedelta(seconds=2)  # instead of 2 minutes, so the test needn't wait
MODIFIED = datetime(2026, 1, 1, tzinfo=UTC)


class LoggingProvider:
    model = "text-embedding-3-small"
    dimensions = 1536

    def __init__(self, log: Path) -> None:
        self.log = log

    def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        with self.log.open("a", encoding="utf-8") as log:
            for text in texts:
                doc_id = next(doc for doc in DOC_IDS if doc in text)
                log.write(f"{os.getpid()} {doc_id}\n")
        return tuple((1.0,) + (0.0,) * (self.dimensions - 1) for _ in texts)


def _drive_file(doc_id: str) -> GoogleDriveFile:
    return GoogleDriveFile(
        id=doc_id,
        name=doc_id,
        mime_type="application/vnd.google-apps.document",
        parents=(),
        created_at=MODIFIED,
        modified_at=MODIFIED,
        web_url=None,
    )


def _slow_document(*args: object, **_kwargs: object) -> GoogleDocsDocument:
    doc_id = str(args[3])
    time.sleep(SECONDS_PER_DOC)
    text = f"{doc_id} notes. " + "The quarterly plan covers hiring and budgets. " * 20
    return GoogleDocsDocument(
        document_id=doc_id,
        title=doc_id,
        body_content=({"paragraph": {"elements": [{"textRun": {"content": text + "\n"}}]}},),
    )


def _no_folder_docs(*_args: object, **_kwargs: object) -> GoogleDriveDocumentsResult:
    return GoogleDriveDocumentsResult(files=(), complete=True)


def _picked_docs(*args: object) -> GoogleDriveDocumentsResult:
    file_ids = cast(Sequence[str], args[3])
    return GoogleDriveDocumentsResult(
        files=tuple(_drive_file(doc_id) for doc_id in file_ids), complete=True
    )


def main(log: Path) -> None:
    # Fake Google at the functions the sync calls. setattr, not assignment: mypy rejects
    # assigning to imported functions and Final constants, which is the point here.
    fakes: tuple[tuple[object, str, object], ...] = (
        (full_sync, "fetch_drive_start_page_token", lambda *_args: "bookmark"),
        (full_sync, "discover_selected_google_docs", _no_folder_docs),
        (drive_scope, "fetch_picked_google_docs", _picked_docs),
        (document_ingestion, "fetch_google_document", _slow_document),
        (run_lifecycle, "SYNC_LEASE", LEASE),
    )
    for module, name, fake in fakes:
        setattr(module, name, fake)

    engine = get_test_engine()
    background.run_worker(
        lambda: Session(engine),
        Settings(sync_concurrency=1, sync_interval_minutes=0),
        LoggingProvider(log),
        poll_seconds=0.1,
        heartbeat_seconds=0.5,
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
