"""Create picked documents: Docs chosen one by one, outside selected folders."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0022_create_picked_documents"
down_revision = "0021_resync_for_owned_shared_docs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "picked_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("google_file_id", sa.String(255), nullable=False),
        sa.Column("name", sa.String(1024), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "google_file_id", name="uq_picked_documents_user_file"),
    )
    op.create_index("ix_picked_documents_user_id", "picked_documents", ["user_id"])


def downgrade() -> None:
    op.drop_table("picked_documents")
