"""Index the stored documents under the fixed-token baseline plans for evaluation."""

import logging
import sys
from collections.abc import Callable
from typing import TextIO

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_embedding_provider
from app.db.models.document import Document
from app.db.models.document_content import DocumentContent
from app.db.session import get_engine
from app.services.document_processing.chunking import BASELINE_FIXED_CONFIGURATIONS, chunker_for
from app.services.document_processing.document_processing import create_document_chunk_set
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.plan_specs import ensure_fixed_baseline_plan
from app.services.document_processing.processing_plans import (
    ProcessingPlanError,
    get_active_processing_plan,
)

logger = logging.getLogger(__name__)


def main(
    session_factory: Callable[[], Session] | None = None,
    provider_factory: Callable[[], EmbeddingProvider] = get_embedding_provider,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    try:
        provider = provider_factory()
    except HTTPException:
        stderr.write("The embedding provider is not configured. Set OPENAI_API_KEY in .env.\n")
        return 1
    lines = []
    total_failed = 0
    try:
        with (session_factory or _default_session)() as session:
            # Baselines share the active plan's embeddings, so only chunking differs.
            embedding_method = get_active_processing_plan(session).embedding_method
            documents = session.execute(
                select(Document, DocumentContent).join(
                    DocumentContent, DocumentContent.document_id == Document.id
                )
            ).all()
            for baseline in BASELINE_FIXED_CONFIGURATIONS:
                plan = ensure_fixed_baseline_plan(session, baseline, embedding_method)
                chunker = chunker_for(plan.chunking_method)
                failed = 0
                for document, content in documents:
                    try:
                        create_document_chunk_set(
                            session,
                            document,
                            content.content,
                            content.content_hash,
                            plan,
                            chunker,
                            provider,
                        )
                    except Exception:
                        # One failed Doc must not stop the others; the count stays visible.
                        session.rollback()
                        logger.exception("Baseline indexing failed for document %s", document.id)
                        failed += 1
                total_failed += failed
                lines.append(
                    f"{plan.name}: {len(documents) - failed} of {len(documents)} documents ready"
                    + (f", {failed} failed (see the log)" if failed else "")
                )
    except (ProcessingPlanError, RuntimeError) as error:
        stderr.write(f"Could not index the baseline plans: {error}\n")
        return 1
    except SQLAlchemyError:
        # Database errors can echo connection details, so report a generic cause only.
        stderr.write(
            "Could not index the baseline plans: the database is unavailable or not migrated. "
            "Start PostgreSQL and run the Alembic migrations.\n"
        )
        return 1
    stdout.write("\n".join(lines) + "\n")
    return 1 if total_failed else 0


def _default_session() -> Session:
    return Session(get_engine())


if __name__ == "__main__":
    raise SystemExit(main())
