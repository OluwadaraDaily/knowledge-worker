import pytest

from app.services.synchronization import drive_scope, full_sync


@pytest.fixture(autouse=True)
def no_drive_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests off the real Drive calls; tests that need them override these."""
    monkeypatch.setattr(full_sync, "fetch_drive_start_page_token", lambda *_args: None)
    monkeypatch.setattr(drive_scope, "cached_google_drive_folders", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(drive_scope, "list_picked_documents", lambda *_args: [])
    # Settings() reads the environment: process one by one unless a test opts in.
    monkeypatch.setenv("SYNC_CONCURRENCY", "1")
