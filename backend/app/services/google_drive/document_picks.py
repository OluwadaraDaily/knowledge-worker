from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models.picked_document import PickedDocument
from app.db.models.sync_state import SyncState


def list_picked_documents(session: Session, user_id: UUID) -> list[PickedDocument]:
    """The user's individually picked Docs, by name."""
    return list(
        session.scalars(
            select(PickedDocument)
            .where(PickedDocument.user_id == user_id)
            .order_by(PickedDocument.name, PickedDocument.google_file_id)
        ).all()
    )


def replace_picked_documents(
    session: Session, user_id: UUID, documents: list[tuple[str, str]]
) -> list[PickedDocument]:
    """Replace the user's picks and return the saved rows."""
    existing = {
        pick.google_file_id: pick
        for pick in session.scalars(
            select(PickedDocument).where(PickedDocument.user_id == user_id)
        ).all()
    }
    requested = dict(documents)
    removed = [pick for file_id, pick in existing.items() if file_id not in requested]
    added = [(file_id, name) for file_id, name in requested.items() if file_id not in existing]

    for pick in removed:
        session.delete(pick)
    for file_id, name in requested.items():
        if file_id in existing:
            existing[file_id].name = name
    for file_id, name in added:
        session.add(PickedDocument(user_id=user_id, google_file_id=file_id, name=name))
    if added or removed:
        # The change feed never reports a picked Doc that didn't change, so only a full
        # sync can index new picks (or drop removed ones): clear the bookmark with them.
        session.execute(
            update(SyncState).where(SyncState.user_id == user_id).values(change_page_token=None)
        )
    session.commit()
    return list_picked_documents(session, user_id)
