"""Estimate and run indexing of a user's stored documents under one processing plan."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.chunking_method import ChunkingMethod
from app.db.models.document import Document
from app.db.models.document_chunk_set import DocumentChunkSet
from app.db.models.document_content import DocumentContent
from app.db.models.processing_plan import ProcessingPlan
from app.services.document_processing.chunking import chunker_for
from app.services.document_processing.document_processing import create_document_chunk_set
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.document_processing.plan_specs import PlanSpec, find_plan
from app.services.document_processing.processing_plans import FIXED_TOKENS_METHOD

logger = logging.getLogger(__name__)

# The chunkers count words; OpenAI bills tokens, which run about 4/3 of English words.
TOKENS_PER_WORD = 4 / 3
# shortcut: list prices in USD per million tokens as last checked (2025), and the
# dimension choices each model accepts. Update both when OpenAI changes them.
EMBEDDING_MODELS: dict[str, tuple[float, tuple[int, ...]]] = {
    "text-embedding-3-small": (0.02, (512, 1536)),
    "text-embedding-3-large": (0.13, (256, 1024, 3072)),
}


@dataclass(frozen=True, slots=True)
class IndexingEstimate:
    plan_exists: bool
    documents_total: int
    documents_to_index: int
    chunks: int
    words: int
    tokens: int
    cost_usd: float


def documents_needing_index(
    session: Session, user_id: UUID, plan: ProcessingPlan | None
) -> list[tuple[Document, DocumentContent]]:
    """Stored documents with no ready chunk set for their current content under the plan."""
    rows = list(
        session.execute(
            select(Document, DocumentContent)
            .join(DocumentContent, DocumentContent.document_id == Document.id)
            .where(Document.user_id == user_id)
            .order_by(Document.title, Document.id)
        ).tuples()
    )
    if plan is None:
        return rows
    ready = set(
        session.scalars(
            select(DocumentChunkSet.document_id)
            .join(Document, DocumentChunkSet.document_id == Document.id)
            .where(
                Document.user_id == user_id,
                DocumentChunkSet.processing_plan_id == plan.id,
                DocumentChunkSet.status == "ready",
                DocumentChunkSet.content_hash == Document.content_hash,
            )
        )
    )
    return [(document, content) for document, content in rows if document.id not in ready]


def estimate_indexing(session: Session, user_id: UUID, spec: PlanSpec) -> IndexingEstimate:
    """Chunk the documents locally to count what embedding them would cost; no API calls."""
    plan = find_plan(session, spec)
    pending = documents_needing_index(session, user_id, plan)
    # A transient method describes the chunker without saving anything.
    chunker = chunker_for(
        ChunkingMethod(
            method=spec.method,
            chunk_size=spec.chunk_size,
            chunk_overlap=spec.chunk_overlap if spec.method == FIXED_TOKENS_METHOD else None,
        )
    )
    chunks = [chunk for _, content in pending for chunk in chunker.chunk(content.content)]
    words = sum(chunk.token_count for chunk in chunks)
    tokens = round(words * TOKENS_PER_WORD)
    price, _dimensions = EMBEDDING_MODELS[spec.model]
    total = session.scalar(select(func.count(Document.id)).where(Document.user_id == user_id))
    return IndexingEstimate(
        plan_exists=plan is not None,
        documents_total=total or 0,
        documents_to_index=len(pending),
        chunks=len(chunks),
        words=words,
        tokens=tokens,
        cost_usd=tokens / 1_000_000 * price,
    )


def index_plan(
    session: Session,
    user_id: UUID,
    plan: ProcessingPlan,
    provider: EmbeddingProvider,
    *,
    on_document: Callable[[bool], None] = lambda _failed: None,
) -> int:
    """Index every document the plan is missing; returns how many failed."""
    chunker = chunker_for(plan.chunking_method)
    failed = 0
    for document, content in documents_needing_index(session, user_id, plan):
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
            # One failed document must not stop the others; the count stays visible.
            session.rollback()
            logger.exception("Indexing plan %s failed for document %s", plan.name, document.id)
            failed += 1
            on_document(True)
            continue
        on_document(False)
    return failed
