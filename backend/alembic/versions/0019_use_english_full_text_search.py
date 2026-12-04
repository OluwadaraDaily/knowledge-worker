"""Index chunk text with the English text-search configuration.

'simple' kept stop words and did not stem, so natural questions ("what is our refund
policy?") matched nothing once every word was required. 'english' drops stop words and
stems ("refunds" matches "refund"). The column is derived from chunk text, so rebuilding
it loses no data.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0019_use_english_full_text_search"
down_revision = "0018_add_sync_run_failures"
branch_labels = None
depends_on = None


def _replace_search_vector(configuration: str) -> None:
    op.drop_index("ix_chunks_search_vector", table_name="chunks")
    op.drop_column("chunks", "search_vector")
    op.add_column(
        "chunks",
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed(
                f"to_tsvector('{configuration}', coalesce(heading, '') || ' ' || content)",
                persisted=True,
            ),
        ),
    )
    op.create_index("ix_chunks_search_vector", "chunks", ["search_vector"], postgresql_using="gin")


def upgrade() -> None:
    _replace_search_vector("english")


def downgrade() -> None:
    _replace_search_vector("simple")
