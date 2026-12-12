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


def test_picking_lists_fetch_only_what_is_not_cached_and_all_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[list[str]] = []
    folder = GoogleDriveFolder(id="f", name="F", parents=())

    def list_in_parallel(*args: object) -> dict[str, object]:
        wanted = cast(list[str], args[-1])
        requests.append(list(wanted))
        values: dict[str, object] = {"documents": (), "folders": (folder,), "root": "root-id"}
        return {listing: values[listing] for listing in wanted}

    monkeypatch.setattr(folder_cache, "list_drive_in_parallel", list_in_parallel)
    connection = _connection()

    def picking(refresh: bool = False) -> object:
        return folder_cache.cached_drive_listings_for_picking(
            cast(Session, object()), Settings(), connection, refresh=refresh
        )

    first = picking()
    picking()
    picking(refresh=True)

    assert first == ((), (folder,), "root-id")
    # Everything at once at first; nothing while cached; Refresh re-lists Drive but keeps
    # My Drive's id, which never changes.
    assert requests == [["documents", "folders", "root"], ["documents", "folders"]]


def test_picking_reuses_a_folder_list_cached_by_the_folder_tree(
    monkeypatch: pytest.MonkeyPatch, listings: list[str]
) -> None:
    requests: list[list[str]] = []

    def list_in_parallel(*args: object) -> dict[str, object]:
        wanted = cast(list[str], args[-1])
        requests.append(list(wanted))
        return {listing: () if listing != "root" else "root-id" for listing in wanted}

    monkeypatch.setattr(folder_cache, "list_drive_in_parallel", list_in_parallel)
    connection = _connection()
    _folders(connection)  # opening the Folders tab cached the folder list

    folder_cache.cached_drive_listings_for_picking(cast(Session, object()), Settings(), connection)

    assert requests == [["documents", "root"]]
