from pathlib import Path

import pytest
from sqlalchemy.engine import Engine

from app.core.config import Settings, get_settings
from app.db.session import get_database_url, get_engine, get_test_database_url, get_test_engine


def test_database_url_requires_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()

    with pytest.raises(RuntimeError, match="DATABASE_URL is not configured"):
        get_database_url()


def test_engine_is_created_lazily_from_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    get_settings.cache_clear()

    engine = get_engine()

    assert isinstance(engine, Engine)
    assert engine.pool is not None
    engine.dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


def test_test_database_url_is_required_and_isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://dev")
    monkeypatch.setenv("TEST_DATABASE_URL", "")
    get_settings.cache_clear()

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL is not configured"):
        get_test_database_url()

    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql://dev")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="must differ"):
        get_test_database_url()


def test_test_engine_uses_test_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("TEST_DATABASE_URL", "sqlite:///test.db")
    get_settings.cache_clear()
    get_test_engine.cache_clear()

    engine = get_test_engine()

    assert str(engine.url) == "sqlite:///test.db"
    engine.dispose()
    get_test_engine.cache_clear()
    get_settings.cache_clear()


def test_settings_read_the_repo_root_env_file_from_any_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Running from backend/ (uv run, an IDE) used to miss the root .env and skip DB tests.
    (tmp_path / ".env").write_text("TEST_DATABASE_URL=from-the-working-directory\n")
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)

    env_file = Path(str(Settings.model_config["env_file"]))

    assert env_file.is_absolute()
    assert (env_file.parent / ".env.example").is_file()  # the repository root
    assert Settings().test_database_url != "from-the-working-directory"


def test_relative_log_and_evals_paths_are_read_from_the_repo_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # From backend/, "backend/logs/app.log" used to land in backend/backend/logs.
    monkeypatch.chdir(tmp_path)
    repo_root = Path(str(Settings.model_config["env_file"])).parent

    relative = Settings(log_file="backend/logs/app.log", evals_dir=Path("backend/evals"))
    absolute = Settings(log_file=str(tmp_path / "app.log"), evals_dir=tmp_path)

    assert relative.log_file == str(repo_root / "backend" / "logs" / "app.log")
    assert relative.evals_dir == repo_root / "backend" / "evals"
    assert (absolute.log_file, absolute.evals_dir) == (str(tmp_path / "app.log"), tmp_path)
    assert Settings(log_file="").log_file == ""  # file logging stays off
