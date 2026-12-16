"""Kill a sync worker mid-sync and check the next worker finishes the run without
re-embedding the Docs the dead one already indexed."""

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import Engine, delete, func, inspect, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.embedding_method import EmbeddingMethod
from app.db.models.google_connection import GoogleConnection
from app.db.models.picked_document import PickedDocument
from app.db.models.processing_plan import ProcessingPlan
from app.db.models.sync_run import SyncRun
from app.db.models.sync_state import SyncState
from app.db.models.user import User
from app.db.session import get_test_engine
from app.services.document_processing.plan_specs import ensure_default_processing_plan
from app.services.synchronization.run_lifecycle import create_sync_run
from tests.db.crash_worker import DOC_IDS, LoggingProvider

BACKEND_DIR = Path(__file__).resolve().parents[2]
EMAIL = "crash-test@example.com"


@pytest.fixture
def engine() -> Iterator[Engine]:
    try:
        engine = get_test_engine()
        with engine.connect() as connection:
            migrated = inspect(connection).has_table("sync_runs")
    except (RuntimeError, OperationalError):
        _skip_or_fail("Isolated test database is not configured or not reachable")
    if not migrated:
        _skip_or_fail("Isolated test database is not migrated")
    yield engine
    engine.dispose()


def _skip_or_fail(reason: str) -> None:
    if os.environ.get("CI"):
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture
def queued_run(engine: Engine) -> Iterator[UUID]:
    """Commit a user with six picked Docs and a queued run; the worker processes see
    only committed rows. Removes them afterwards and restores the active plan."""
    with Session(engine) as session:
        session.execute(delete(User).where(User.email == EMAIL))  # a crashed earlier run
        previous = session.scalar(select(ProcessingPlan.id).where(ProcessingPlan.is_active))
        # Switching plans clears every account's change bookmark; put them back afterwards.
        bookmarks = {
            state_id: token
            for state_id, token in session.execute(
                select(SyncState.id, SyncState.change_page_token).where(
                    SyncState.change_page_token.is_not(None)
                )
            )
        }
        plan = ensure_default_processing_plan(
            session,
            embedding_model=LoggingProvider.model,
            embedding_dimensions=LoggingProvider.dimensions,
        )
        user = User(email=EMAIL)
        session.add(user)
        session.flush()
        connection = GoogleConnection(user_id=user.id, google_account_id=EMAIL, email=EMAIL)
        session.add(connection)
        session.flush()
        session.add_all(
            PickedDocument(user_id=user.id, google_file_id=doc_id, name=doc_id)
            for doc_id in DOC_IDS
        )
        run_id = create_sync_run(session, user.id, connection.id).id
        # Rows this test created, to delete afterwards; existing ones are left alone.
        created = [
            (model, row.id)
            for label, model, row in (
                ("processing plan", ProcessingPlan, plan.plan),
                ("chunking method", ChunkingMethod, plan.chunking_method),
                ("embedding method", EmbeddingMethod, plan.embedding_method),
            )
            if label in plan.created
        ]
    try:
        yield run_id
    finally:
        with Session(engine) as session:
            session.execute(delete(User).where(User.email == EMAIL))
            for model, row_id in created:  # the plan first: it references the methods
                session.execute(delete(model).where(model.id == row_id))
            if previous is not None:
                # Two statements: one UPDATE swapping the flag could briefly leave two
                # plans active and trip the one-active-plan constraint.
                session.execute(update(ProcessingPlan).values(is_active=False))
                session.execute(
                    update(ProcessingPlan)
                    .where(ProcessingPlan.id == previous)
                    .values(is_active=True)
                )
            for state_id, token in bookmarks.items():
                session.execute(
                    update(SyncState)
                    .where(SyncState.id == state_id)
                    .values(change_page_token=token)
                )
            session.commit()


def _start_worker(log: Path, output: Path) -> subprocess.Popen[bytes]:
    with output.open("ab") as out:  # the child keeps its own copy of the handle
        return subprocess.Popen(
            [sys.executable, "-m", "tests.db.crash_worker", str(log)],
            cwd=BACKEND_DIR,
            stdout=out,
            stderr=subprocess.STDOUT,
        )


def _wait_for(engine: Engine, run_id: UUID, done: Callable[[SyncRun], bool]) -> SyncRun:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        with Session(engine, expire_on_commit=False) as session:
            run = session.get(SyncRun, run_id)
            if run is not None and done(run):
                return run
        time.sleep(0.1)
    raise AssertionError("The sync run did not reach the expected state in 30s")


def _indexed_doc_ids(engine: Engine, run_id: UUID) -> list[str]:
    with Session(engine) as session:
        user_id = session.scalar(select(SyncRun.user_id).where(SyncRun.id == run_id))
        return list(
            session.scalars(
                select(Document.google_file_id)
                .join(DocumentChunkSet, DocumentChunkSet.document_id == Document.id)
                .where(Document.user_id == user_id, DocumentChunkSet.status == "ready")
            )
        )


def test_a_killed_workers_run_is_finished_by_the_next_without_re_embedding(
    engine: Engine, queued_run: UUID, tmp_path: Path
) -> None:
    log, output = tmp_path / "embedded.log", tmp_path / "workers.log"
    first = _start_worker(log, output)
    try:
        _wait_for(engine, queued_run, lambda run: run.documents_indexed >= 2)
    finally:
        first.send_signal(signal.SIGKILL)  # no cleanup: as if the machine lost power
        first.wait()
    indexed_by_the_dead_worker = set(_indexed_doc_ids(engine, queued_run))
    assert 2 <= len(indexed_by_the_dead_worker) < len(DOC_IDS), output.read_text()

    second = _start_worker(log, output)
    try:
        run = _wait_for(engine, queued_run, lambda run: run.status not in ("pending", "running"))
    finally:
        second.send_signal(signal.SIGKILL)
        second.wait()

    assert run.status == "completed", output.read_text()
    assert run.attempts == 2
    # The second attempt skipped what the first had committed and indexed the rest.
    assert run.documents_skipped == len(indexed_by_the_dead_worker)
    assert run.documents_indexed == len(DOC_IDS) - len(indexed_by_the_dead_worker)
    # Every Doc ends up indexed exactly once.
    indexed = _indexed_doc_ids(engine, queued_run)
    assert sorted(indexed) == sorted(DOC_IDS)
    embedded_by_second = {
        doc_id
        for pid, doc_id in (line.split() for line in log.read_text().splitlines())
        if int(pid) == second.pid
    }
    assert not embedded_by_second & indexed_by_the_dead_worker
    with Session(engine) as session:
        assert session.scalar(
            select(func.count()).select_from(Document).where(Document.google_file_id.in_(DOC_IDS))
        ) == len(DOC_IDS)
