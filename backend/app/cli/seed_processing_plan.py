"""Create or reuse the default heading-aware processing plan and make it active."""

import sys
from collections.abc import Callable
from typing import TextIO

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_engine
from app.services.document_processing.plan_specs import ensure_default_processing_plan
from app.services.document_processing.processing_plans import ProcessingPlanError


def main(
    session_factory: Callable[[], Session] | None = None,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    settings = get_settings()
    try:
        with (session_factory or _default_session)() as session:
            result = ensure_default_processing_plan(
                session,
                embedding_model=settings.embedding_model,
                embedding_dimensions=settings.embedding_dimensions,
            )
            lines = [
                f"Active processing plan: {result.plan.name} ({result.plan.id})",
                f"Chunking method: {result.chunking_method.name}",
                f"Embedding method: {result.embedding_method.name}",
                "Created: " + (", ".join(result.created) if result.created else "nothing new"),
            ]
            if result.replaced_plan_name is not None:
                lines.append(f"Replaced active plan: {result.replaced_plan_name}")
    except (ProcessingPlanError, RuntimeError) as error:
        stderr.write(f"Could not seed the processing plan: {error}\n")
        return 1
    except SQLAlchemyError:
        # Database errors can echo connection details, so report a generic cause only.
        stderr.write(
            "Could not seed the processing plan: the database is unavailable or not migrated. "
            "Start PostgreSQL and run the Alembic migrations.\n"
        )
        return 1

    stdout.write("\n".join(lines) + "\n")
    return 0


def _default_session() -> Session:
    return Session(get_engine())


if __name__ == "__main__":
    raise SystemExit(main())
