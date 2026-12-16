"""Record which Google connection a sync run is for, so a worker can run queued runs."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0025_queue_sync_runs"
down_revision = "0024_create_conversations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sync_runs",
        sa.Column(
            "google_connection_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("google_connections.id", ondelete="CASCADE"),
        ),
    )
    # The worker polls for the oldest pending run.
    op.create_index(
        "ix_sync_runs_pending",
        "sync_runs",
        ["created_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("ix_sync_runs_pending", table_name="sync_runs")
    op.drop_column("sync_runs", "google_connection_id")
