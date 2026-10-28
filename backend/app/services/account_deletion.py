import logging
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_run import SyncRun
from app.db.models.user import User
from app.services.auth.credentials import CredentialEncryptionError, decrypt_credential
from app.services.auth.oauth import GoogleOAuthClient, OAuthExchangeError
from app.services.synchronization.full_sync import (
    PENDING,
    RUNNING,
    STALE_RUN_AFTER,
    SyncAlreadyRunningError,
)

logger = logging.getLogger(__name__)


def delete_all_user_data(
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    oauth_client: GoogleOAuthClient | None = None,
) -> bool:
    """Revoke Google access, then delete the user and everything stored for them.

    Returns whether Google confirmed the revocation; local deletion happens either way.
    """
    active_run = session.scalar(
        select(SyncRun).where(
            SyncRun.user_id == connection.user_id,
            SyncRun.status.in_((PENDING, RUNNING)),
            SyncRun.updated_at > datetime.now(UTC) - STALE_RUN_AFTER,
        )
    )
    if active_run is not None:
        # A running sync would write documents back after the wipe.
        raise SyncAlreadyRunningError("Wait for the running sync to finish, then try again")

    revoked = False
    token = connection.refresh_token_encrypted or connection.access_token_encrypted
    if token:
        try:
            client = oauth_client or GoogleOAuthClient(settings)
            client.revoke(decrypt_credential(token, settings))
            revoked = True
        except (OAuthExchangeError, CredentialEncryptionError) as error:
            # Best effort: an unreachable Google must not block deleting local data.
            logger.warning("Google access could not be revoked: %s", type(error).__name__)

    # Every user-owned table cascades from users: connection, tokens, folders, documents,
    # content, chunk sets, chunks with embeddings, sync runs, and sync state.
    session.execute(delete(User).where(User.id == connection.user_id))
    session.commit()
    logger.info("Deleted all local data for a user (Google access revoked=%s)", revoked)
    return revoked
