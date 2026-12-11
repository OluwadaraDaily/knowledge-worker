"""Keep each connection's Drive folder list in memory for a few minutes.

Listing every folder takes seconds, and the folder tree, saving folders and incremental
syncs all need it. Callers that must not miss a new or moved folder pass refresh=True.
"""

from datetime import UTC, datetime, timedelta
from threading import Lock
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.interfaces import GoogleDriveFolder
from app.services.google_drive.google_connections import (
    fetch_drive_root_folder_id,
    list_all_google_drive_folders,
)

FOLDER_CACHE_TTL = timedelta(minutes=10)
# Shown in the folder picker; selecting it includes only Docs directly in My Drive.
MY_DRIVE_NAME = "My Drive (top level)"

_cache: dict[UUID, tuple[datetime, tuple[GoogleDriveFolder, ...]]] = {}
# My Drive's id never changes for an account, so it is kept until disconnect.
_root_ids: dict[UUID, str] = {}
_lock = Lock()


def cached_google_drive_folders(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    *,
    refresh: bool = False,
) -> tuple[GoogleDriveFolder, ...]:
    """Owned folders, from memory when listed less than FOLDER_CACHE_TTL ago."""
    if not refresh:
        with _lock:
            entry = _cache.get(connection.id)
        if entry is not None and datetime.now(UTC) - entry[0] < FOLDER_CACHE_TTL:
            return entry[1]
    listed_at = datetime.now(UTC)
    folders = list_all_google_drive_folders(session, settings, connection)
    with _lock:
        _cache[connection.id] = (listed_at, folders)
    return folders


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
        _root_ids.pop(connection_id, None)
