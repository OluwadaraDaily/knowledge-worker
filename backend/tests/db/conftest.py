"""Fixtures for tests against the isolated Postgres test database (TEST_DATABASE_URL)."""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.session import get_test_engine


def _skip_or_fail(reason: str) -> None:
    if os.environ.get("CI"):
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture
def session() -> Iterator[Session]:
    try:
        engine = get_test_engine()
        connection = engine.connect()
    except (RuntimeError, OperationalError):
        _skip_or_fail("Isolated test database is not configured or not reachable")
    transaction = connection.begin()
    if not inspect(connection).has_table("chunks"):
        transaction.rollback()
        connection.close()
        engine.dispose()
        _skip_or_fail("Isolated test database is not migrated")

    db_session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield db_session
    finally:
        db_session.close()
        transaction.rollback()
        connection.close()
        engine.dispose()
