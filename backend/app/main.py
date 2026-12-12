import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.errors.google import google_api_error_handler, google_credential_error_handler
from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging, request_id
from app.db.session import get_engine
from app.integrations.google.client import GoogleApiError
from app.services.auth.credentials import GoogleCredentialError
from app.services.synchronization.run_lifecycle import fail_interrupted_sync_runs

logger = logging.getLogger("app.http")


async def log_request(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Give each request an ID that every log line it causes carries, and time it."""
    # Generated server-side, never read from the client, so log lines cannot be forged.
    current_id = uuid4().hex[:8]
    token = request_id.set(current_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("%s %s failed", request.method, request.url.path)
        raise
    else:
        logger.info(
            "%s %s -> %d in %.0fms",
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - started) * 1000,
        )
        response.headers["X-Request-ID"] = current_id
        return response
    finally:
        request_id.reset(token)


@asynccontextmanager
async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
    # A restart kills in-process background syncs; release their runs so the user can
    # sync again immediately instead of waiting for the 15-minute staleness rule.
    try:
        with Session(get_engine()) as session:
            interrupted = fail_interrupted_sync_runs(session)
        if interrupted:
            logger.warning("Marked %d interrupted sync runs as failed", interrupted)
    except (RuntimeError, SQLAlchemyError) as error:
        logger.warning("Skipped interrupted-sync recovery: %s", type(error).__name__)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_file)
    application = FastAPI(
        title="Private Knowledge Worker API",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[str(origin).rstrip("/") for origin in settings.cors_origins],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["X-Request-ID"],
    )
    application.middleware("http")(log_request)
    application.add_exception_handler(GoogleApiError, google_api_error_handler)
    application.add_exception_handler(GoogleCredentialError, google_credential_error_handler)
    application.include_router(api_router, prefix="/api/v1")
    return application


app = create_app()
