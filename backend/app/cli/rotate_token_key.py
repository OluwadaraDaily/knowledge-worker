"""Re-encrypt stored Google tokens with the first key in TOKEN_ENCRYPTION_KEY."""

import sys
from collections.abc import Callable
from typing import TextIO

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_engine
from app.services.auth.credentials import CredentialEncryptionError, rotate_credentials


def main(
    session_factory: Callable[[], Session] | None = None,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    try:
        with (session_factory or _default_session)() as session:
            rotated = rotate_credentials(session, get_settings())
    except CredentialEncryptionError as error:
        stderr.write(f"Nothing was changed: {error}. Keep the old key in the list.\n")
        return 1
    except SQLAlchemyError:
        # Database errors can echo connection details, so report a generic cause only.
        stderr.write("Nothing was changed: the database is unavailable or not migrated.\n")
        return 1
    stdout.write(
        f"Re-encrypted {rotated} stored tokens with the first key. "
        "You can now remove the old keys from TOKEN_ENCRYPTION_KEY.\n"
    )
    return 0


def _default_session() -> Session:
    return Session(get_engine())


if __name__ == "__main__":
    raise SystemExit(main())
