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
    # Runs queued by the old in-process API have no connection, so the worker would never
    # claim them and they would block new syncs. Fail them; the user syncs again.
    op.execute(
        "UPDATE sync_runs SET status = 'failed', "
        "error_message = 'Interrupted by an upgrade. Sync again.', completed_at = now() "
        "WHERE status = 'pending'"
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
