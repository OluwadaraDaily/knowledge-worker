import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.logging import configure_logging
from app.main import create_app


def test_every_log_line_of_a_request_carries_the_returned_request_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app()

    @app.get("/logs-something")
    def logs_something() -> dict[str, str]:
        # Sync endpoints run in a worker thread; the request ID must follow them there.
        logging.getLogger("app.test").info("Inside the endpoint")
        return {}

    with caplog.at_level(logging.INFO, logger="app"):
        response = TestClient(app).get("/logs-something")

    request_id = response.headers["X-Request-ID"]
    endpoint_line = next(r for r in caplog.records if r.message == "Inside the endpoint")
    access_line = next(r for r in caplog.records if r.name == "app.http")
    assert endpoint_line.__dict__["request_id"] == request_id
    assert access_line.__dict__["request_id"] == request_id
    assert access_line.getMessage().startswith("GET /logs-something -> 200 in ")


def test_unhandled_errors_are_logged_with_their_request_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app()

    @app.get("/explodes")
    def explodes() -> None:
        raise RuntimeError("boom")

    with caplog.at_level(logging.INFO, logger="app"):
        response = TestClient(app, raise_server_exceptions=False).get("/explodes")

    assert response.status_code == 500
    failure = next(r for r in caplog.records if r.getMessage() == "GET /explodes failed")
    assert failure.exc_info is not None
    assert failure.__dict__["request_id"] != "-"


def test_logs_are_written_to_the_configured_file_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    logger = logging.getLogger("app")
    monkeypatch.setattr(logger, "handlers", [])
    log_file = tmp_path / "nested" / "app.log"

    configure_logging(str(log_file))
    configure_logging(str(log_file))
    logging.getLogger("app.test").warning("Written to disk")
    for handler in logger.handlers:
        handler.flush()
        handler.close()

    assert len(logger.handlers) == 2
    line = log_file.read_text(encoding="utf-8").strip()
    assert line.endswith("WARNING [req=-] app.test: Written to disk")
