from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Typed application settings loaded from the environment and local .env."""

    model_config = SettingsConfigDict(
        # The repo-root .env, wherever the command runs from (repo root, backend/, an IDE).
        env_file=BACKEND_DIR.parent / ".env",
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
    chat_model: str = "gpt-4.1-mini"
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
    cors_origins: list[AnyHttpUrl] = [
        AnyHttpUrl("http://localhost:5173"),
        AnyHttpUrl("http://127.0.0.1:5173"),
    ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
