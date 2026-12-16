"""Store the fictional Larkspur sample docs for a demo user, so visitors can try the app."""

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, Settings
from app.db.models.user import User
from app.integrations.google.interfaces import GoogleDriveFile
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.plan_indexing import index_plan
from app.services.document_processing.plan_specs import PlanSpec, ensure_plan
from app.services.document_processing.processing_plans import (
    DEFAULT_HEADING_AWARE_MAX_TOKENS,
    HEADING_AWARE_METHOD,
)
from app.services.ingestion.document_persistence import persist_document_and_content

# .invalid never resolves, so no Google account or allowlist entry can match it.
DEMO_EMAIL = "demo@demo.invalid"
SAMPLE_DOCS_DIR = REPO_ROOT / "docs" / "examples" / "sample-docs"
# Prefixes the file name in google_file_id, so a sample doc can never clash with a Drive id.
SAMPLE_FILE_PREFIX = "sample:"
# The app page that shows one sample doc; its last segment is the file name.
DEMO_DOCUMENTS_PATH = "/demo/documents/"


@dataclass(frozen=True, slots=True)
class DemoSeed:
    user_id: UUID
    plan_name: str
    documents: int
    failed: int


def demo_plan_spec(settings: Settings) -> PlanSpec:
    """The default heading-aware plan, created inactive so seeding never switches the owner's."""
    return PlanSpec(
        HEADING_AWARE_METHOD,
        DEFAULT_HEADING_AWARE_MAX_TOKENS,
        None,
        settings.embedding_model,
        settings.embedding_dimensions,
    )


def seed_demo(
    session: Session,
    settings: Settings,
    provider: EmbeddingProvider,
    docs_dir: Path = SAMPLE_DOCS_DIR,
) -> DemoSeed:
    """Store and index every sample doc; re-running embeds only docs whose text changed."""
    paths = sorted(docs_dir.glob("*.md"))
    if not paths:
        raise FileNotFoundError(f"No sample docs found in {docs_dir}")
    user = session.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user is None:
        user = User(email=DEMO_EMAIL, name="Demo")
        session.add(user)
        session.commit()
    for path in paths:
        text = path.read_text(encoding="utf-8")
        persist_document_and_content(
            session,
            user.id,
            GoogleDriveFile(
                id=SAMPLE_FILE_PREFIX + path.stem,
                name=_title(text) or path.stem,
                mime_type="text/markdown",
                parents=(),
                created_at=None,
                modified_at=None,
                # Relative, so source links open the app's own reader on whatever host serves it.
                web_url=DEMO_DOCUMENTS_PATH + path.stem,
            ),
            text,
        )
    plan = ensure_plan(session, demo_plan_spec(settings))
    failed = index_plan(session, user.id, plan, provider)
    return DemoSeed(user_id=user.id, plan_name=plan.name, documents=len(paths), failed=failed)


def _title(text: str) -> str | None:
    first_line = text.lstrip().split("\n", 1)[0]
    return first_line.removeprefix("# ").strip() if first_line.startswith("# ") else None
