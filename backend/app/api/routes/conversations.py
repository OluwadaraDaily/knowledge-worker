from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies.viewer import Viewer, require_viewer
from app.api.schemas.chat import SavedAnswer
from app.api.schemas.conversations import (
    ConversationResponse,
    ConversationSummary,
    ConversationTurnResponse,
)
from app.db.session import get_session
from app.services.conversations.store import find_conversation, list_conversations, list_turns

conversations_router = APIRouter(prefix="/conversations")


@conversations_router.get(
    "", response_model=list[ConversationSummary], summary="List saved chats, newest first"
)
def get_conversations(
    session: Annotated[Session, Depends(get_session)],
    viewer: Annotated[Viewer, Depends(require_viewer)],
) -> list[ConversationSummary]:
    return [
        ConversationSummary(id=chat.id, title=chat.title, updated_at=chat.updated_at)
        for chat in list_conversations(session, viewer.owner)
    ]


@conversations_router.get(
    "/{conversation_id}", response_model=ConversationResponse, summary="Open a saved chat"
)
def get_conversation(
    conversation_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    viewer: Annotated[Viewer, Depends(require_viewer)],
) -> ConversationResponse:
    chat = find_conversation(session, viewer.owner, conversation_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="That chat was not found")
    return ConversationResponse(
        id=chat.id,
        title=chat.title,
        updated_at=chat.updated_at,
        turns=[
            ConversationTurnResponse(
                question=turn.question, answer=SavedAnswer.model_validate(turn.answer)
            )
            for turn in list_turns(session, chat)
        ],
    )
