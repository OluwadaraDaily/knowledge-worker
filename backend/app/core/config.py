from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Typed application settings loaded from the environment and local .env."""

    model_config = SettingsConfigDict(
        # The repo-root .env, wherever the command runs from (repo root, backend/, an IDE).
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: str | None = None
    test_database_url: str | None = None
    backend_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:8000")
    frontend_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:5173")
    oauth_client_id: str | None = None
    oauth_client_secret: str | None = None
    token_encryption_key: str | None = None
    openai_api_key: SecretStr | None = None
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = Field(default=1536, gt=0)
    chat_model: str = "gpt-4.1"
    # Re-orders hybrid search results with a local cross-encoder before answering; off by default.
    reranker: Literal["none", "cross-encoder"] = "none"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    # Docs downloaded and embedded at once during a sync; 1 processes them one by one.
    sync_concurrency: int = Field(default=4, ge=1, le=16)
    # The sync worker queues an incremental sync this often for each synced account; 0 = off.
    sync_interval_minutes: int = Field(default=10, ge=0)
    # Private evaluation datasets and saved runs (git-ignored); read by the evals API.
    evals_dir: Path = BACKEND_DIR / "evals"
    # Empty disables file logging (tests do this); console logging is always on.
    log_file: str = str(BACKEND_DIR / "logs" / "app.log")
    oauth_scopes: list[str] = [
        "openid",
        "email",
        "profile",
        "https://www.googleapis.com/auth/drive.readonly",
        "https://www.googleapis.com/auth/documents.readonly",
    ]
    # Google accounts that may sign in. Empty allows any account, except in production.
    allowed_emails: list[str] = []
    # The account that may use evaluations, whose datasets and runs are shared files.
    # Unset allows any signed-in account, except in production.
    owner_email: str | None = None
    # Demo chats run on the owner's OpenAI key: caps per visitor address per hour and per UTC day.
    demo_chats_per_address_per_hour: int = Field(default=20, ge=1)
    demo_chats_per_day: int = Field(default=200, ge=1)
    cors_origins: list[AnyHttpUrl] = [
        AnyHttpUrl("http://localhost:5173"),
        AnyHttpUrl("http://127.0.0.1:5173"),
    ]

    # Relative paths are read from the repo root, like .env itself, whatever the cwd.
    @field_validator("log_file")
    @classmethod
    def _log_file_from_repo_root(cls, value: str) -> str:
        if not value:  # empty turns file logging off
            return value
        return str(REPO_ROOT / value)  # an absolute value is kept as it is

    @field_validator("allowed_emails")
    @classmethod
    def _normalize_allowed_emails(cls, value: list[str]) -> list[str]:
        return [email.strip().lower() for email in value if email.strip()]

    def email_allowed(self, email: str) -> bool:
        """Whether a Google account may sign in; an empty list fails closed in production."""
        if not self.allowed_emails:
            return self.environment != "production"
        return email.strip().lower() in self.allowed_emails

    def is_owner(self, email: str) -> bool:
        """Whether an account may use owner-only features; unset fails closed in production."""
        if not self.owner_email:
            return self.environment != "production"
        return email.strip().lower() == self.owner_email.strip().lower()

    @field_validator("evals_dir")
    @classmethod
    def _evals_dir_from_repo_root(cls, value: Path) -> Path:
        return REPO_ROOT / value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
