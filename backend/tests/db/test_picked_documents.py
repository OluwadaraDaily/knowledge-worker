from sqlalchemy.orm import Session

from app.db.models.google_connection import GoogleConnection
from app.db.models.sync_state import SyncState
from app.db.models.user import User
from app.services.google_drive.document_picks import (
    list_picked_documents,
    replace_picked_documents,
)


def _user_with_bookmark(session: Session, email: str) -> tuple[User, SyncState]:
    user = User(email=email)
    session.add(user)
    session.flush()
    connection = GoogleConnection(user_id=user.id, google_account_id=email, email=email)
    session.add(connection)
    session.flush()
    state = SyncState(
        user_id=user.id, google_connection_id=connection.id, change_page_token="bookmark"
    )
    session.add(state)
    session.commit()
    return user, state


def test_picking_docs_saves_them_and_forces_a_full_sync(session: Session) -> None:
    user, state = _user_with_bookmark(session, "picker@example.com")

    saved = replace_picked_documents(session, user.id, [("doc-a", "A"), ("doc-b", "B")])

    assert [(pick.google_file_id, pick.name) for pick in saved] == [("doc-a", "A"), ("doc-b", "B")]
    session.refresh(state)
    # The change feed never reports an unchanged Doc, so new picks need a full sync.
    assert state.change_page_token is None


def test_renaming_picks_keeps_the_bookmark_but_removing_one_drops_it(session: Session) -> None:
    user, state = _user_with_bookmark(session, "renamer@example.com")
    replace_picked_documents(session, user.id, [("doc-a", "A"), ("doc-b", "B")])
    state.change_page_token = "bookmark"
    session.commit()

    replace_picked_documents(session, user.id, [("doc-a", "A renamed"), ("doc-b", "B")])
    session.refresh(state)
    assert state.change_page_token == "bookmark"

    remaining = replace_picked_documents(session, user.id, [("doc-b", "B")])
    session.refresh(state)
    assert [pick.google_file_id for pick in remaining] == ["doc-b"]
    assert state.change_page_token is None


def test_picks_belong_to_one_user(session: Session) -> None:
    first, _ = _user_with_bookmark(session, "first@example.com")
    second, _ = _user_with_bookmark(session, "second@example.com")
    replace_picked_documents(session, first.id, [("doc-a", "A")])

    replace_picked_documents(session, second.id, [])

    assert [pick.google_file_id for pick in list_picked_documents(session, first.id)] == ["doc-a"]
    assert list_picked_documents(session, second.id) == []
