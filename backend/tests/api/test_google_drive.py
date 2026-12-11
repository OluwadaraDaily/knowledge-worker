from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes import google_drive as google_drive_module
from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.db.session import get_session
from app.integrations.google.client import GoogleApiError
from app.integrations.google.interfaces import GoogleDriveFile, GoogleDriveFolder
from app.main import create_app


class ConnectionSession:
    def __init__(self, connection: GoogleConnection | None) -> None:
        self.connection = connection

    def scalar(self, statement: object) -> GoogleConnection | None:
        del statement
        return self.connection


class SelectedFolderSession(ConnectionSession):
    def __init__(self, connection: GoogleConnection, folders: list[IndexedFolder]) -> None:
        super().__init__(connection)
        self.folders = folders
        self.commits = 0

    def scalars(self, statement: object) -> object:
        del statement

        class Result:
            def __init__(self, folders: list[IndexedFolder]) -> None:
                self.folders = folders

            def all(self) -> list[IndexedFolder]:
                return self.folders

        return Result(self.folders)

    def add(self, folder: IndexedFolder) -> None:
        self.folders.append(folder)

    def delete(self, folder: IndexedFolder) -> None:
        self.folders.remove(folder)

    def execute(self, _statement: object) -> None:
        pass

    def commit(self) -> None:
        self.commits += 1


@pytest.fixture(autouse=True)
def no_live_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(google_drive_module, "find_live_sync_run", lambda *_args: None)


def test_google_drive_folder_tree_requires_a_connection() -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: ConnectionSession(None)
    try:
        with TestClient(app) as test_client:
            response = test_client.get("/api/v1/drive/folders/tree")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Google account is not connected"}


def test_get_google_drive_folder_tree_returns_nested_nodes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    app.dependency_overrides[get_session] = lambda: ConnectionSession(connection)
    calls: list[bool] = []

    def fake_cached_folders(
        _session: Session,
        _settings: Settings,
        given_connection: GoogleConnection,
        *,
        refresh: bool = False,
    ) -> tuple[GoogleDriveFolder, ...]:
        assert given_connection is connection
        calls.append(refresh)
        return (
            GoogleDriveFolder(id="child", name="Child", parents=("parent",)),
            GoogleDriveFolder(id="parent", name="Parent", parents=()),
        )

    monkeypatch.setattr(google_drive_module, "cached_google_drive_folders", fake_cached_folders)

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.get("/api/v1/drive/folders/tree")
            refreshed = test_client.get("/api/v1/drive/folders/tree?refresh=true")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == [
        # My Drive comes first, without children: it covers only Docs directly in it.
        {"id": "my-drive", "name": "My Drive (top level)", "children": []},
        {
            "id": "parent",
            "name": "Parent",
            "children": [{"id": "child", "name": "Child", "children": []}],
        },
    ]
    assert refreshed.json() == response.json()
    # The Refresh button asks Drive again; opening the picker uses the cache.
    assert calls == [False, True]


def test_selected_folders_can_be_loaded_and_replaced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    session = SelectedFolderSession(
        connection,
        [IndexedFolder(user_id=connection.user_id, google_folder_id="old", name="Old")],
    )
    app.dependency_overrides[get_session] = lambda: session
    monkeypatch.setattr(
        google_drive_module,
        "cached_google_drive_folders",
        lambda *_args, **_kwargs: (
            GoogleDriveFolder(id="old", name="Old", parents=()),
            GoogleDriveFolder(id="new", name="New", parents=()),
        ),
    )

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            loaded = test_client.get("/api/v1/drive/folders/selected")
            replaced = test_client.put(
                "/api/v1/drive/folders/selected",
                json={"folders": [{"id": "new", "name": "New"}]},
            )
    finally:
        app.dependency_overrides.clear()

    assert loaded.status_code == 200
    assert loaded.json() == [{"id": "old", "name": "Old"}]
    assert replaced.status_code == 200
    assert replaced.json() == [{"id": "new", "name": "New"}]
    assert session.commits == 1


def test_selected_folders_cannot_change_while_a_sync_is_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    old = IndexedFolder(user_id=connection.user_id, google_folder_id="old", name="Old")
    session = SelectedFolderSession(connection, [old])
    app.dependency_overrides[get_session] = lambda: session
    monkeypatch.setattr(google_drive_module, "find_live_sync_run", lambda *_args: object())

    def must_not_call_google(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a running sync must be detected before calling Google")

    monkeypatch.setattr(google_drive_module, "cached_google_drive_folders", must_not_call_google)

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.put(
                "/api/v1/drive/folders/selected",
                json={"folders": [{"id": "new", "name": "New"}]},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert response.json() == {"detail": "Wait for the running sync to finish, then change folders"}
    assert session.folders == [old]
    assert session.commits == 0


def test_selected_folders_reject_unowned_folder_ids() -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    session = SelectedFolderSession(connection, [])
    app.dependency_overrides[get_session] = lambda: session

    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setattr(
                google_drive_module,
                "cached_google_drive_folders",
                lambda *_args, **_kwargs: (
                    GoogleDriveFolder(id="owned", name="Owned", parents=()),
                ),
            )
            with TestClient(app) as test_client:
                test_client.cookies.set("google_connection_id", str(connection.id))
                response = test_client.put(
                    "/api/v1/drive/folders/selected",
                    json={"folders": [{"id": "shared", "name": "Shared"}]},
                )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Selected folders must belong to the connected Google Drive account"
    }
    assert session.commits == 0


def test_selected_folders_reject_duplicate_ids() -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    session = SelectedFolderSession(connection, [])
    app.dependency_overrides[get_session] = lambda: session

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.put(
                "/api/v1/drive/folders/selected",
                json={
                    "folders": [
                        {"id": "same", "name": "One"},
                        {"id": "same", "name": "Two"},
                    ]
                },
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert response.json() == {"detail": "Selected folders must be unique"}
    assert session.commits == 0


@pytest.mark.parametrize(
    ("error", "status_code", "detail"),
    [
        (
            GoogleApiError("provider rejected token", kind="authentication", status_code=401),
            401,
            "Google authentication is no longer valid; reconnect Google",
        ),
        (
            GoogleApiError("provider response contains a secret"),
            502,
            "Google API request failed",
        ),
    ],
)
def test_google_drive_folder_tree_hides_provider_errors(
    monkeypatch: pytest.MonkeyPatch,
    error: GoogleApiError,
    status_code: int,
    detail: str,
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    app.dependency_overrides[get_session] = lambda: ConnectionSession(connection)
    monkeypatch.setattr(
        google_drive_module,
        "cached_google_drive_folders",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(error),
    )

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.get("/api/v1/drive/folders/tree")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}
    assert "provider response contains a secret" not in response.text


def test_google_drive_folder_tree_reports_rate_limits_with_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    app.dependency_overrides[get_session] = lambda: ConnectionSession(connection)
    monkeypatch.setattr(
        google_drive_module,
        "cached_google_drive_folders",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            GoogleApiError(
                "Google API rate limit exceeded",
                kind="rate_limit",
                status_code=429,
                retry_after_seconds=3,
            )
        ),
    )

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.get("/api/v1/drive/folders/tree")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "3"
    assert response.json() == {"detail": "Google API rate limit exceeded; please try again later"}


def test_saving_a_folder_missing_from_the_cached_list_checks_drive_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    session = SelectedFolderSession(connection, [])
    app.dependency_overrides[get_session] = lambda: session
    refreshes: list[bool] = []

    def folders(*_args: object, refresh: bool = False) -> tuple[GoogleDriveFolder, ...]:
        refreshes.append(refresh)
        # The folder was created in Drive after the cached list was made.
        new = (GoogleDriveFolder(id="new", name="New", parents=()),) if refresh else ()
        return (GoogleDriveFolder(id="old", name="Old", parents=()), *new)

    monkeypatch.setattr(google_drive_module, "cached_google_drive_folders", folders)

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            saved_old = test_client.put(
                "/api/v1/drive/folders/selected", json={"folders": [{"id": "old", "name": "Old"}]}
            )
            saved_new = test_client.put(
                "/api/v1/drive/folders/selected", json={"folders": [{"id": "new", "name": "New"}]}
            )
    finally:
        app.dependency_overrides.clear()

    assert saved_old.status_code == 200
    assert saved_new.status_code == 200
    assert saved_new.json() == [{"id": "new", "name": "New"}]
    # The cache answers the first save; only the unknown folder triggers a fresh listing.
    assert refreshes == [False, False, True]


@pytest.mark.parametrize(
    ("chosen", "saved"),
    [
        # My Drive holds every folder, yet choosing it with one is not an ancestor conflict.
        (
            [{"id": "my-drive", "name": "anything"}, {"id": "top", "name": "Top"}],
            [{"id": "my-drive", "name": "My Drive (top level)"}, {"id": "top", "name": "Top"}],
        ),
        (
            [{"id": "my-drive", "name": "anything"}],
            [{"id": "my-drive", "name": "My Drive (top level)"}],
        ),
    ],
)
def test_my_drive_can_be_saved_alone_or_with_folders_inside_it(
    monkeypatch: pytest.MonkeyPatch, chosen: list[dict[str, str]], saved: list[dict[str, str]]
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    session = SelectedFolderSession(connection, [])
    app.dependency_overrides[get_session] = lambda: session
    monkeypatch.setattr(
        google_drive_module,
        "cached_google_drive_folders",
        lambda *_args, **_kwargs: (GoogleDriveFolder(id="top", name="Top", parents=("my-drive",)),),
    )

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.put("/api/v1/drive/folders/selected", json={"folders": chosen})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert sorted(response.json(), key=lambda folder: folder["id"]) == saved


@pytest.mark.parametrize(
    ("documents", "status_code"),
    [
        ([{"id": "doc/../../x", "name": "Bad"}], 422),  # ids go into a Drive URL path
        ([{"id": "doc-1", "name": "A"}, {"id": "doc-1", "name": "A"}], 422),
        ([{"id": "doc-1", "name": "A"}], 200),
    ],
)
def test_picked_docs_are_validated_before_saving(
    monkeypatch: pytest.MonkeyPatch, documents: list[dict[str, str]], status_code: int
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    app.dependency_overrides[get_session] = lambda: SelectedFolderSession(connection, [])
    saved: list[object] = []

    def replace(_session: object, _user_id: object, pairs: list[tuple[str, str]]) -> list[object]:
        saved.append(pairs)
        return [SimpleNamespace(google_file_id=file_id, name=name) for file_id, name in pairs]

    monkeypatch.setattr(google_drive_module, "replace_picked_documents", replace)

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.put(
                "/api/v1/drive/documents/picked", json={"documents": documents}
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == status_code
    if status_code == 200:
        assert response.json() == [{"id": "doc-1", "name": "A"}]
    else:
        assert saved == []


def test_picked_docs_cannot_change_while_a_sync_is_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    app.dependency_overrides[get_session] = lambda: SelectedFolderSession(connection, [])
    monkeypatch.setattr(google_drive_module, "find_live_sync_run", lambda *_args: object())

    def must_not_save(*_args: object) -> None:
        raise AssertionError("a running sync must block changes")

    monkeypatch.setattr(google_drive_module, "replace_picked_documents", must_not_save)

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.put(
                "/api/v1/drive/documents/picked",
                json={"documents": [{"id": "doc-1", "name": "A"}]},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409


def test_owned_docs_come_with_their_folder_path_and_ancestors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app()
    connection = GoogleConnection(
        id=uuid4(),
        user_id=uuid4(),
        google_account_id="google-id",
        email="user@example.com",
        scopes=["drive.readonly"],
    )
    app.dependency_overrides[get_session] = lambda: ConnectionSession(connection)

    def doc(file_id: str, *parents: str) -> GoogleDriveFile:
        return GoogleDriveFile(
            id=file_id,
            name=file_id.title(),
            mime_type="application/vnd.google-apps.document",
            parents=parents,
            created_at=None,
            modified_at=None,
            web_url=None,
        )

    refreshes: list[bool] = []

    def listings(
        *_args: object, refresh: bool = False
    ) -> tuple[tuple[GoogleDriveFile, ...], tuple[GoogleDriveFolder, ...], str]:
        refreshes.append(refresh)
        documents = (
            doc("nested", "interviews"),
            doc("loose", "my-drive"),
            doc("shared", "someone-elses-folder"),
            doc("looping", "loop-a"),
        )
        folders = (
            GoogleDriveFolder(id="research", name="Research", parents=("my-drive",)),
            GoogleDriveFolder(id="interviews", name="Interviews", parents=("research",)),
            # Malformed Drive data must not hang the request.
            GoogleDriveFolder(id="loop-a", name="A", parents=("loop-b",)),
            GoogleDriveFolder(id="loop-b", name="B", parents=("loop-a",)),
        )
        return documents, folders, "my-drive"

    monkeypatch.setattr(google_drive_module, "cached_drive_listings_for_picking", listings)

    try:
        with TestClient(app) as test_client:
            test_client.cookies.set("google_connection_id", str(connection.id))
            response = test_client.get("/api/v1/drive/documents")
            test_client.get("/api/v1/drive/documents?refresh=true")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    by_id = {document["id"]: document for document in response.json()}
    assert by_id["nested"]["path"] == ["Research", "Interviews"]
    assert by_id["nested"]["folder_ids"] == ["interviews", "research"]
    assert by_id["nested"]["in_my_drive"] is False
    assert by_id["loose"]["path"] == []
    assert by_id["loose"]["in_my_drive"] is True
    assert by_id["loose"]["folder_ids"] == ["my-drive"]
    assert by_id["shared"]["folder_ids"] == []
    assert by_id["looping"]["folder_ids"] == ["loop-a", "loop-b"]
    assert refreshes == [False, True]
