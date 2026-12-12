"""Request and response models for the google auth API."""

from pydantic import BaseModel, Field


class GoogleConnectionStatus(BaseModel):
    connected: bool
    email: str | None = None
    scopes: list[str] = Field(default_factory=list)
    token_expires_at: str | None = None


class GoogleDriveVerification(BaseModel):
    authenticated: bool
    email: str
