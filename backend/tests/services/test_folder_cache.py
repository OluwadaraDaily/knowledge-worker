from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.interfaces import GoogleDriveFolder
from app.services.google_drive import folder_cache


def _connection() -> GoogleConnection:
    return GoogleConnection(id=uuid4(), user_id=uuid4(), google_account_id="g", email="u@x.com")


@pytest.fixture
def listings(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def list_folders(*args: object) -> tuple[GoogleDriveFolder, ...]:
        connection = cast(GoogleConnection, args[2])
        calls.append(str(connection.id))
        return (GoogleDriveFolder(id=f"folder-{len(calls)}", name="F", parents=()),)

    monkeypatch.setattr(folder_cache, "list_all_google_drive_folders", list_folders)
    return calls


def _folders(connection: GoogleConnection, *, refresh: bool = False) -> str:
    folders = folder_cache.cached_google_drive_folders(
        cast(Session, object()), Settings(), connection, refresh=refresh
    )
    return folders[0].id


def test_folders_are_listed_once_and_reused_until_refreshed(listings: list[str]) -> None:
    connection = _connection()

    assert _folders(connection) == "folder-1"
    assert _folders(connection) == "folder-1"
    assert _folders(connection, refresh=True) == "folder-2"
    assert _folders(connection) == "folder-2"
    assert len(listings) == 2


def test_cached_folders_expire_and_are_kept_per_connection(
    listings: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = _connection(), _connection()
    _folders(first)
    _folders(second)
    assert len(listings) == 2  # one listing per connection

    later = datetime.now(UTC) + folder_cache.FOLDER_CACHE_TTL
    monkeypatch.setattr(folder_cache, "datetime", type("Clock", (), {"now": lambda _tz: later}))
    _folders(first)

    assert len(listings) == 3


def test_forgotten_connections_are_listed_again(listings: list[str]) -> None:
    connection = _connection()
    _folders(connection)

    folder_cache.forget_google_drive_folders(connection.id)
    _folders(connection)

    assert len(listings) == 2


def test_a_failed_listing_is_not_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args: object) -> tuple[GoogleDriveFolder, ...]:
        raise RuntimeError("Drive is down")

    monkeypatch.setattr(folder_cache, "list_all_google_drive_folders", fail)
    connection = _connection()

    with pytest.raises(RuntimeError):
        _folders(connection)
    assert connection.id not in folder_cache._cache


def test_my_drive_id_is_fetched_once_and_dropped_on_forget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fetches: list[None] = []

    def fetch(*_args: object) -> str:
        fetches.append(None)
        return "root-id"

    monkeypatch.setattr(folder_cache, "fetch_drive_root_folder_id", fetch)
    connection = _connection()

    def root() -> str:
        return folder_cache.cached_drive_root_id(cast(Session, object()), Settings(), connection)

    assert root() == root() == "root-id"
    folder_cache.forget_google_drive_folders(connection.id)
    root()

    assert len(fetches) == 2


def test_owned_docs_are_cached_until_refreshed_or_forgotten(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listings: list[None] = []

    def list_docs(*_args: object) -> tuple[()]:
        listings.append(None)
        return ()

    monkeypatch.setattr(folder_cache, "list_all_owned_google_docs", list_docs)
    connection = _connection()

    def docs(refresh: bool = False) -> None:
        folder_cache.cached_owned_google_docs(
            cast(Session, object()), Settings(), connection, refresh=refresh
        )

    docs()
    docs()
    docs(refresh=True)
    folder_cache.forget_google_drive_folders(connection.id)
    docs()

    assert len(listings) == 3
