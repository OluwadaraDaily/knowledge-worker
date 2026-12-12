"""Run Google API calls with the user's access token, refreshing it once when Google refuses."""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.integrations.google.client import GoogleApiError
from app.services.auth.credentials import get_valid_google_access_token, refresh_google_access_token


def run_with_google_access_token[ResultT](
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    operation: Callable[[str], ResultT],
) -> ResultT:
    """Run a Drive operation and retry once with a freshly refreshed token."""
    access_token = get_valid_google_access_token(session, settings, connection)
    try:
        return operation(access_token)
    except GoogleApiError as error:
        if error.kind != "authentication":
            raise
        refreshed_token = refresh_google_access_token(session, settings, connection)
        return operation(refreshed_token)


def run_in_parallel_with_google_access_token[ItemT, ResultT](
    session: Session,
    settings: Settings,
    connection: GoogleConnection,
    items: Sequence[ItemT],
    work: Callable[[str, ItemT], ResultT],
) -> list[ResultT | GoogleApiError]:
    """Run network-only work per item at once; each result or its Google error, in order.

    The token is read (and refreshed) on this thread only, since a refresh writes to the
    database. Like single requests, items refused for authentication are retried once
    with a refreshed token.
    """

    def run(access_token: str, pending: Sequence[ItemT]) -> list[ResultT | GoogleApiError]:
        def attempt(item: ItemT) -> ResultT | GoogleApiError:
            try:
                return work(access_token, item)
            except GoogleApiError as error:
                return error

        workers = max(1, min(len(pending), settings.sync_concurrency))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            return list(executor.map(attempt, pending))

    if not items:
        return []
    results = run(get_valid_google_access_token(session, settings, connection), items)
    expired = [
        index
        for index, result in enumerate(results)
        if isinstance(result, GoogleApiError) and result.kind == "authentication"
    ]
    if expired:
        retried = run(
            refresh_google_access_token(session, settings, connection),
            [items[index] for index in expired],
        )
        for index, result in zip(expired, retried, strict=True):
            results[index] = result
    return results


def every_page[ItemT](
    fetch_page: Callable[[str | None], tuple[Sequence[ItemT], str | None]],
) -> tuple[ItemT, ...]:
    """Follow page tokens to the end; a repeated token means Drive is looping."""
    items: list[ItemT] = []
    page_token: str | None = None
    seen_page_tokens: set[str] = set()
    while True:
        page_items, page_token = fetch_page(page_token)
        items.extend(page_items)
        if page_token is None:
            return tuple(items)
        if page_token in seen_page_tokens:
            raise GoogleApiError(
                "Google Drive returned a non-advancing page token", kind="malformed"
            )
        seen_page_tokens.add(page_token)
