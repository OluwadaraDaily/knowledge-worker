"""Give sync runs a worker lease and an attempt count, so a dead worker's run is retried."""

import sqlalchemy as sa

from alembic import op

revision = "0026_lease_sync_runs"
down_revision = "0025_queue_sync_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sync_runs", sa.Column("lease_expires_at", sa.DateTime(timezone=True)))
    op.add_column(
        "sync_runs", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0")
    )
    # Runs left running before leases existed have no lease, so the worker would never
    # reclaim them. Expire their lease now so the next worker poll picks them up.
    op.execute(
        "UPDATE sync_runs SET lease_expires_at = now() "
        "WHERE status = 'running' AND google_connection_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("sync_runs", "attempts")
    op.drop_column("sync_runs", "lease_expires_at")
