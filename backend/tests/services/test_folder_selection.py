from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.google_connection import GoogleConnection
from app.db.models.indexed_folder import IndexedFolder
from app.integrations.google.interfaces import GoogleDriveFile, GoogleDriveFolder
from app.services.google_drive import document_discovery as document_discovery_module
from app.services.google_drive.folder_selection import (
    FolderSelectionValidationError,
    list_selected_folders,
    replace_selected_folders,
    validate_selected_folders,
)
from app.services.google_drive.google_connections import GoogleDriveDocumentsResult


class ScalarResult:
    def __init__(self, values: list[IndexedFolder]) -> None:
        self.values = values

    def all(self) -> list[IndexedFolder]:
        return self.values


class SelectionSession:
    def __init__(self, folders: list[IndexedFolder]) -> None:
        self.folders = folders
        self.added: list[IndexedFolder] = []
        self.deleted: list[IndexedFolder] = []
        self.executed: list[object] = []
        self.commits = 0

    def execute(self, statement: object) -> None:
        self.executed.append(statement)

    def scalars(self, _statement: object) -> ScalarResult:
        return ScalarResult(self.folders)

    def add(self, folder: IndexedFolder) -> None:
        self.folders.append(folder)
        self.added.append(folder)

    def delete(self, folder: IndexedFolder) -> None:
        self.folders.remove(folder)
        self.deleted.append(folder)

    def commit(self) -> None:
        self.commits += 1


def test_replace_selected_folders_updates_adds_and_removes_sources() -> None:
    user_id = uuid4()
    existing = IndexedFolder(user_id=user_id, google_folder_id="keep", name="Old name")
    remove = IndexedFolder(user_id=user_id, google_folder_id="remove", name="Remove me")
    session = SelectionSession([existing, remove])

    selected = replace_selected_folders(
        cast(Session, session),
        user_id,
        [("keep", "New name"), ("new", "New folder")],
    )

    assert [(folder.google_folder_id, folder.name) for folder in selected] == [
        ("keep", "New name"),
        ("new", "New folder"),
    ]
    assert session.deleted == [remove]
    assert [folder.google_folder_id for folder in session.added] == ["new"]
    assert session.commits == 1
    # Adding a folder clears the incremental bookmark so the next sync is full.
    [clear_token] = session.executed
    assert "UPDATE sync_states SET change_page_token" in str(clear_token)


def test_removing_a_folder_also_forces_a_full_sync() -> None:
    user_id = uuid4()
    keep = IndexedFolder(user_id=user_id, google_folder_id="keep", name="Keep")
    remove = IndexedFolder(user_id=user_id, google_folder_id="remove", name="Remove")
    session = SelectionSession([keep, remove])

    replace_selected_folders(cast(Session, session), user_id, [("keep", "Keep")])

    [clear_token] = session.executed
    assert "UPDATE sync_states SET change_page_token" in str(clear_token)


def test_renaming_only_keeps_the_incremental_bookmark() -> None:
    user_id = uuid4()
    keep = IndexedFolder(user_id=user_id, google_folder_id="keep", name="Old")
    session = SelectionSession([keep])

    replace_selected_folders(cast(Session, session), user_id, [("keep", "New")])

    assert session.executed == []


def test_list_selected_folders_uses_the_session_query() -> None:
    user_id = uuid4()
    folder = IndexedFolder(user_id=user_id, google_folder_id="folder", name="Folder")
    session = SelectionSession([folder])

    assert list_selected_folders(cast(Session, session), user_id) == [folder]


def test_validate_selected_folders_uses_owned_names_and_rejects_unknown_ids() -> None:
    available = (
        GoogleDriveFolder(id="parent", name="Parent", parents=()),
        GoogleDriveFolder(id="child", name="Child", parents=("parent",)),
    )

    assert validate_selected_folders(available, ["child"]) == [("child", "Child")]
    try:
        validate_selected_folders(available, ["not-owned"])
    except FolderSelectionValidationError as error:
        assert str(error) == "Selected folders must belong to the connected Google Drive account"
    else:
        raise AssertionError("Expected unknown folder validation to fail")


def test_validate_selected_folders_rejects_duplicate_and_ancestor_selections() -> None:
    available = (
        GoogleDriveFolder(id="parent", name="Parent", parents=()),
        GoogleDriveFolder(id="child", name="Child", parents=("parent",)),
    )

    for selected_ids, message in [
        (["parent", "parent"], "Selected folders must be unique"),
        (["parent", "child"], "Select either a folder or one of its descendants, not both"),
    ]:
        try:
            validate_selected_folders(available, selected_ids)
        except FolderSelectionValidationError as error:
            assert str(error) == message
        else:
            raise AssertionError("Expected invalid folder selection to fail")


def test_discover_selected_docs_asks_drive_only_about_the_selected_folder_trees(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = GoogleConnection(
        user_id=uuid4(), google_account_id="account", email="user@example.com"
    )
    asked: list[object] = []

    def list_documents(*args: object) -> GoogleDriveDocumentsResult:
        asked.append(args[-1])
        return GoogleDriveDocumentsResult(
            files=tuple(
                GoogleDriveFile(
                    id=name.lower(),
                    name=name,
                    mime_type="application/vnd.google-apps.document",
                    parents=("nested",),
                    created_at=None,
                    modified_at=None,
                    web_url=None,
                )
                for name in ("Zebra", "apple")
            ),
            complete=True,
            other_files=4,
        )

    monkeypatch.setattr(
        document_discovery_module, "list_google_drive_documents_with_status", list_documents
    )
    # root > selected > nested, and an unselected sibling folder.
    folder_parents: dict[str, tuple[str, ...]] = {
        "root": (),
        "selected": ("root",),
        "nested": ("selected",),
        "other": ("root",),
    }

    discovered = document_discovery_module.discover_selected_google_docs(
        cast(Session, SelectionSession([])), Settings(), connection, {"selected"}, folder_parents
    )
    nothing_selected = document_discovery_module.discover_selected_google_docs(
        cast(Session, SelectionSession([])), Settings(), connection, set(), folder_parents
    )

    assert asked == [["nested", "selected"]]
    assert [document.id for document in discovered.files] == ["apple", "zebra"]
    assert discovered.other_files == 4
    assert nothing_selected == GoogleDriveDocumentsResult((), complete=True)


def _doc_in(*parents: str) -> GoogleDriveFile:
    return GoogleDriveFile(
        id="doc",
        name="Doc",
        mime_type="application/vnd.google-apps.document",
        parents=parents,
        created_at=None,
        modified_at=None,
        web_url=None,
    )


# my-drive > top > nested; "loose" Docs sit directly in my-drive.
TREE: dict[str, tuple[str, ...]] = {"top": ("my-drive",), "nested": ("top",)}


@pytest.mark.parametrize(
    ("selected", "parents", "included"),
    [
        ({"my-drive"}, ("my-drive",), True),  # a Doc directly in My Drive
        ({"my-drive"}, ("nested",), False),  # selecting My Drive is not "everything"
        ({"top"}, ("my-drive",), False),
        ({"top"}, ("nested",), True),
        ({"my-drive", "top"}, ("nested",), True),
    ],
)
def test_selecting_my_drive_covers_only_docs_directly_in_it(
    selected: set[str], parents: tuple[str, ...], included: bool
) -> None:
    assert (
        document_discovery_module.is_in_selected_folders(
            _doc_in(*parents), selected, TREE, "my-drive"
        )
        is included
    )


def test_discovery_with_my_drive_selected_asks_only_about_my_drive_itself(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[object] = []

    def list_documents(*args: object) -> GoogleDriveDocumentsResult:
        asked.append(args[-1])
        return GoogleDriveDocumentsResult((), complete=True)

    monkeypatch.setattr(
        document_discovery_module, "list_google_drive_documents_with_status", list_documents
    )
    connection = GoogleConnection(user_id=uuid4(), google_account_id="a", email="u@x.com")

    document_discovery_module.discover_selected_google_docs(
        cast(Session, SelectionSession([])), Settings(), connection, {"my-drive"}, TREE, "my-drive"
    )
    document_discovery_module.discover_selected_google_docs(
        cast(Session, SelectionSession([])),
        Settings(),
        connection,
        {"my-drive", "top"},
        TREE,
        "my-drive",
    )

    assert asked == [["my-drive"], ["my-drive", "nested", "top"]]
