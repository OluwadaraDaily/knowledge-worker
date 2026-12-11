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
from app.services.google_drive.google_connections import list_all_google_drive_folders

FOLDER_CACHE_TTL = timedelta(minutes=10)

_cache: dict[UUID, tuple[datetime, tuple[GoogleDriveFolder, ...]]] = {}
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


def forget_google_drive_folders(connection_id: UUID) -> None:
    """Drop a connection's folders, e.g. when it is disconnected."""
    with _lock:
        _cache.pop(connection_id, None)
