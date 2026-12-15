import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

# Before app imports: tests must never write to the developer's log file.
os.environ["LOG_FILE"] = ""
# Tests must never reach the developer's database (startup recovery writes to it).
os.environ["DATABASE_URL"] = ""
# The developer's sign-in allowlist must not decide which test accounts may sign in.
os.environ["ALLOWED_EMAILS"] = "[]"
os.environ["OWNER_EMAIL"] = ""

from app.core.config import get_settings
from app.main import create_app
from app.services.google_drive import folder_cache


@pytest.fixture(autouse=True)
def no_real_openai_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep a developer's local OPENAI_API_KEY from reaching tests or paid API calls."""
    monkeypatch.setenv("OPENAI_API_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def empty_folder_cache(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test starts without cached folders, and never asks Google for My Drive's id."""
    folder_cache._cache.clear()
    folder_cache._docs_cache.clear()
    folder_cache._root_ids.clear()
    monkeypatch.setattr(folder_cache, "fetch_drive_root_folder_id", lambda *_args: "my-drive")
    yield
    folder_cache._cache.clear()
    folder_cache._docs_cache.clear()
    folder_cache._root_ids.clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client
