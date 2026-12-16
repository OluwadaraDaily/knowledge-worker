"""Saved chats: who owns them, their turns, and keeping only the most recent."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.orm import Session

from app.db.models.conversation import Conversation, ConversationTurn

MAX_CONVERSATIONS = 20
# A demo session lasts an hour and is never resumed, so its chats can go after a day.
DEMO_CHATS_KEPT_FOR = timedelta(days=1)
TITLE_LENGTH = 200


@dataclass(frozen=True, slots=True)
class Owner:
    """A Google account's user, or one demo visitor (the demo user plus their session)."""

    user_id: UUID
    demo_session: str | None = None


def _owned_by(owner: Owner) -> ColumnElement[bool]:
    return (Conversation.user_id == owner.user_id) & (
        Conversation.demo_session.is_not_distinct_from(owner.demo_session)
    )


def list_conversations(session: Session, owner: Owner) -> list[Conversation]:
    """The owner's chats, most recently used first."""
    return list(
        session.scalars(
            select(Conversation)
            .where(_owned_by(owner))
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        )
    )


def find_conversation(session: Session, owner: Owner, conversation_id: UUID) -> Conversation | None:
    """The chat if it exists and belongs to the owner; anyone else's looks missing."""
    return session.scalar(
        select(Conversation).where(Conversation.id == conversation_id, _owned_by(owner))
    )


def list_turns(session: Session, conversation: Conversation) -> list[ConversationTurn]:
    return list(
        session.scalars(
            select(ConversationTurn)
            .where(ConversationTurn.conversation_id == conversation.id)
            .order_by(ConversationTurn.created_at, ConversationTurn.id)
        )
    )


def start_conversation(session: Session, owner: Owner, first_question: str) -> Conversation:
    """A new chat titled by its first question; past the limit, the oldest chats go."""
    conversation = Conversation(
        user_id=owner.user_id,
        demo_session=owner.demo_session,
        title=first_question[:TITLE_LENGTH],
        updated_at=datetime.now(UTC),
    )
    session.add(conversation)
    session.flush()
    kept = list_conversations(session, owner)[:MAX_CONVERSATIONS]
    session.execute(
        delete(Conversation).where(
            _owned_by(owner), Conversation.id.not_in([chat.id for chat in kept])
        )
    )
    # Expired demo sessions never start another chat, so the limit above never reaches them.
    session.execute(
        delete(Conversation).where(
            Conversation.demo_session.is_not(None),
            Conversation.updated_at < datetime.now(UTC) - DEMO_CHATS_KEPT_FOR,
        )
    )
    return conversation


def add_turn(
    session: Session, conversation: Conversation, question: str, answer: dict[str, Any]
) -> None:
    """Save an answered question and mark the chat as just used."""
    now = datetime.now(UTC)
    session.add(
        ConversationTurn(
            conversation_id=conversation.id, question=question, answer=answer, created_at=now
        )
    )
    conversation.updated_at = now
    session.commit()
