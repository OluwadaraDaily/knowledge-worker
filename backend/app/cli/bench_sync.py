"""Time folder loading and syncs against the stored Google connection.

Prints only times and counts: never Doc titles, folder names, ids or credentials.
Modes: folders (folder tree three times), sync (what the Sync button runs),
full (a full pass over the selected folders). Use --database to run against a copy.
"""

import argparse
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_optional_embedding_provider
from app.core.config import get_settings
from app.db.models.google_connection import GoogleConnection
from app.db.session import get_database_url
from app.integrations.google.client import GoogleApiClient
from app.services.document_processing.document_processing import create_document_chunk_set
from app.services.google_drive.folder_hierarchy import (
    GoogleFolderNode,
    list_google_folder_hierarchy,
)
from app.services.synchronization import document_sync
from app.services.synchronization.full_sync import run_initial_sync
from app.services.synchronization.incremental_sync import run_sync
from app.services.synchronization.run_lifecycle import create_sync_run, find_live_sync_run

stats: dict[str, list[float]] = defaultdict(list)


def timed[**P, R](label: str, function: Callable[P, R]) -> Callable[P, R]:
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        start = time.perf_counter()
        try:
            return function(*args, **kwargs)
        finally:
            stats[label].append(time.perf_counter() - start)

    return wrapper


def google_label(url: str, query: str) -> str:
    if "docs.googleapis.com" in url:
        return "google: download Doc"
    if "/changes" in url:
        return "google: change feed"
    if "in parents" in query:
        return "google: list files in folders"
    if "folder" in query:
        return "google: list folders"
    return "google: other"


def _install_timers() -> None:
    original_get_json = GoogleApiClient.get_json

    def get_json(self: GoogleApiClient, access_token: str, url: str, **kwargs: Any) -> object:
        label = google_label(url, (kwargs.get("params") or {}).get("q", ""))
        return timed(label, original_get_json)(self, access_token, url, **kwargs)

    GoogleApiClient.get_json = get_json  # type: ignore[method-assign]
    # Replaced in document_sync's namespace, where the sync looks the name up.
    document_sync.__dict__["create_document_chunk_set"] = timed(
        "chunk+embed+save per Doc", create_document_chunk_set
    )


def _report(title: str, total: float) -> None:
    sys.stdout.write(f"\n== {title}: {total:.2f}s\n")
    for label, times in sorted(stats.items()):
        sys.stdout.write(
            f"  {label:28s} calls={len(times):4d} "
            f"total={sum(times):7.2f}s avg={sum(times) / len(times):.2f}s\n"
        )
    stats.clear()


def _count(nodes: tuple[GoogleFolderNode, ...]) -> int:
    return sum(1 + _count(node.children) for node in nodes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["folders", "sync", "full"])
    parser.add_argument("--database", help="database name to use instead of the configured one")
    args = parser.parse_args(argv)

    settings = get_settings()
    url = make_url(get_database_url())
    if args.database:
        url = url.set(database=args.database)
    _install_timers()
    provider = get_optional_embedding_provider()
    if provider is not None:
        provider.embed = timed("openai: embed request", provider.embed)  # type: ignore[method-assign]

    with Session(create_engine(url, hide_parameters=True)) as session:
        connection = session.scalars(select(GoogleConnection)).first()
        if connection is None:
            sys.stderr.write("No Google connection: connect Google in the app first.\n")
            return 1
        if args.mode == "folders":
            for attempt in range(1, 4):
                start = time.perf_counter()
                tree = list_google_folder_hierarchy(session, settings, connection)
                _report(
                    f"folder tree #{attempt} ({_count(tree)} folders)", time.perf_counter() - start
                )
            return 0
        if provider is None:
            sys.stderr.write("OPENAI_API_KEY is not set: syncs need it.\n")
            return 1
        if find_live_sync_run(session, connection.user_id) is not None:
            sys.stderr.write("A sync is running: wait for it to finish.\n")
            return 1
        run = create_sync_run(session, connection.user_id)
        start = time.perf_counter()
        if args.mode == "sync":
            run = run_sync(session, settings, connection, provider, run)
        else:
            run = run_initial_sync(session, settings, connection, provider, run)
        _report(
            f"{run.sync_type} sync {run.status}: discovered={run.documents_discovered} "
            f"indexed={run.documents_indexed} skipped={run.documents_skipped} "
            f"failed={run.documents_failed}",
            time.perf_counter() - start,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
