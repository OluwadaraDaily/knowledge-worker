"""Add complete progress counters to synchronization runs."""

import sqlalchemy as sa

from alembic import op

revision = "0016_add_sync_run_progress_counts"
down_revision = "0015_add_document_parent_folders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Alembic's default VARCHAR(32) cannot store this revision identifier.
    # Widen it before Alembic records the revision at transaction completion.
    op.alter_column(
        "alembic_version",
        "version_num",
        existing_type=sa.String(length=32),
        type_=sa.String(length=64),
        existing_nullable=False,
    )
    op.add_column(
        "sync_runs", sa.Column("documents_indexed", sa.Integer, nullable=False, server_default="0")
    )
    op.add_column(
        "sync_runs", sa.Column("documents_skipped", sa.Integer, nullable=False, server_default="0")
    )
    op.add_column(
        "sync_runs", sa.Column("documents_deleted", sa.Integer, nullable=False, server_default="0")
    )
    op.create_check_constraint(
        "ck_sync_runs_indexed_nonnegative", "sync_runs", "documents_indexed >= 0"
    )
    op.create_check_constraint(
        "ck_sync_runs_skipped_nonnegative", "sync_runs", "documents_skipped >= 0"
    )
    op.create_check_constraint(
        "ck_sync_runs_deleted_nonnegative", "sync_runs", "documents_deleted >= 0"
    )


def downgrade() -> None:
    op.drop_constraint("ck_sync_runs_deleted_nonnegative", "sync_runs", type_="check")
    op.drop_constraint("ck_sync_runs_skipped_nonnegative", "sync_runs", type_="check")
    op.drop_constraint("ck_sync_runs_indexed_nonnegative", "sync_runs", type_="check")
    op.drop_column("sync_runs", "documents_deleted")
    op.drop_column("sync_runs", "documents_skipped")
    op.drop_column("sync_runs", "documents_indexed")
