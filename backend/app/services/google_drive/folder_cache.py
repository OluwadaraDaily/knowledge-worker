"""Keep each connection's Drive folder list (and Doc list) in memory for a few minutes.

Listing every folder takes seconds, and the folder tree, saving folders and incremental
syncs all need it. Callers that must not miss a new or moved folder pass refresh=True.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import cast
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.interfaces import GoogleDriveFile, GoogleDriveFolder
from app.services.google_drive.google_connections import (
    DriveListing,
    fetch_drive_root_folder_id,
    list_all_google_drive_folders,
    list_drive_in_parallel,
)

FOLDER_CACHE_TTL = timedelta(minutes=10)
# Shown in the folder picker; selecting it includes only Docs directly in My Drive.
MY_DRIVE_NAME = "My Drive (top level)"

_cache: dict[UUID, tuple[datetime, tuple[GoogleDriveFolder, ...]]] = {}
_docs_cache: dict[UUID, tuple[datetime, tuple[GoogleDriveFile, ...]]] = {}
# My Drive's id never changes for an account, so it is kept until disconnect.
_root_ids: dict[UUID, str] = {}
_lock = Lock()


def _cached[ValueT](
    cache: dict[UUID, tuple[datetime, ValueT]],
    connection: GoogleConnection,
    refresh: bool,
    load: Callable[[], ValueT],
) -> ValueT:
    if not refresh:
        with _lock:
            entry = cache.get(connection.id)
        if entry is not None and datetime.now(UTC) - entry[0] < FOLDER_CACHE_TTL:
            return entry[1]
    listed_at = datetime.now(UTC)
    value = load()
    with _lock:
        cache[connection.id] = (listed_at, value)
    return value


def cached_google_drive_folders(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    *,
    refresh: bool = False,
) -> tuple[GoogleDriveFolder, ...]:
    """Owned folders, from memory when listed less than FOLDER_CACHE_TTL ago."""
    return _cached(
        _cache,
        connection,
        refresh,
        lambda: list_all_google_drive_folders(session, settings, connection),
    )


def cached_drive_listings_for_picking(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    *,
    refresh: bool = False,
) -> tuple[tuple[GoogleDriveFile, ...], tuple[GoogleDriveFolder, ...], str]:
    """Owned Docs, owned folders and My Drive's id; whatever isn't cached is fetched at once."""
    now = datetime.now(UTC)
    with _lock:
        docs = _docs_cache.get(connection.id)
        folders = _cache.get(connection.id)
        root_id = _root_ids.get(connection.id)
    wanted: list[DriveListing] = []
    if refresh or docs is None or now - docs[0] >= FOLDER_CACHE_TTL:
        wanted.append("documents")
    if refresh or folders is None or now - folders[0] >= FOLDER_CACHE_TTL:
        wanted.append("folders")
    if root_id is None:
        wanted.append("root")
    loaded = list_drive_in_parallel(session, settings, connection, wanted) if wanted else {}
    with _lock:
        if "documents" in loaded:
            docs = (now, cast(tuple[GoogleDriveFile, ...], loaded["documents"]))
            _docs_cache[connection.id] = docs
        if "folders" in loaded:
            folders = (now, cast(tuple[GoogleDriveFolder, ...], loaded["folders"]))
            _cache[connection.id] = folders
        if "root" in loaded:
            root_id = cast(str, loaded["root"])
            _root_ids[connection.id] = root_id
    assert docs is not None and folders is not None and root_id is not None
    return docs[1], folders[1], root_id


def cached_drive_root_id(session: Session, settings: Settings, connection: GoogleConnection) -> str:
    """My Drive's id, fetched once per connection."""
    with _lock:
        root_id = _root_ids.get(connection.id)
    if root_id is None:
        root_id = fetch_drive_root_folder_id(session, settings, connection)
        with _lock:
            _root_ids[connection.id] = root_id
    return root_id


def forget_google_drive_folders(connection_id: UUID) -> None:
    """Drop a connection's folders, e.g. when it is disconnected."""
    with _lock:
        _cache.pop(connection_id, None)
        _docs_cache.pop(connection_id, None)
        _root_ids.pop(connection_id, None)
