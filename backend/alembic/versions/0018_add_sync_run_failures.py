"""Record which documents a sync run could not process."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0018_add_sync_run_failures"
down_revision = "0017_split_processing_methods"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sync_run_failures",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sync_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("google_file_id", sa.String(255), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("web_url", sa.Text),
        sa.Column("stage", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(50), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["sync_run_id"], ["sync_runs.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_sync_run_failures_sync_run_id", "sync_run_failures", ["sync_run_id"])


def downgrade() -> None:
    op.drop_table("sync_run_failures")
