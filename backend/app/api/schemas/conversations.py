"""Response models for saved chats."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.api.schemas.chat import SavedAnswer


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    updated_at: datetime


class ConversationTurnResponse(BaseModel):
    question: str
    answer: SavedAnswer


class ConversationResponse(ConversationSummary):
    turns: list[ConversationTurnResponse]
