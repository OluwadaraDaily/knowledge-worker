"""Short-lived signed cookies that let a visitor use the demo without a Google account."""

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.user import User
from app.services.auth.credentials import (
    CredentialEncryptionError,
    decrypt_credential,
    encrypt_credential,
)
from app.services.demo.seeding import DEMO_EMAIL

DEMO_COOKIE = "demo_session"
DEMO_SESSION_SECONDS = 60 * 60
# Marks the payload, so no other value encrypted with the same key passes as a demo session.
_PREFIX = "demo-session:"


def new_demo_session(settings: Settings) -> str:
    return encrypt_credential(_PREFIX + uuid4().hex, settings)


def demo_session_id(token: str, settings: Settings) -> str | None:
    """The id inside a demo cookie this server signed less than DEMO_SESSION_SECONDS ago.

    None for any other token. The id tells demo visitors apart, since they share one user.
    """
    try:
        payload = decrypt_credential(token, settings, ttl=DEMO_SESSION_SECONDS)
    except CredentialEncryptionError:
        return None
    return payload.removeprefix(_PREFIX) if payload.startswith(_PREFIX) else None


def demo_user_id(session: Session) -> UUID | None:
    """The seeded demo user, or None when `make seed-demo` has not run."""
    return session.scalar(select(User.id).where(User.email == DEMO_EMAIL))
