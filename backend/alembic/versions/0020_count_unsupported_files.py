"""Count files in the selected folders that sync skips because they are not Google Docs."""

import sqlalchemy as sa

from alembic import op

revision = "0020_count_unsupported_files"
down_revision = "0019_use_english_full_text_search"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sync_runs",
        sa.Column("files_unsupported", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "ck_sync_runs_unsupported_nonnegative", "sync_runs", "files_unsupported >= 0"
    )


def downgrade() -> None:
    op.drop_constraint("ck_sync_runs_unsupported_nonnegative", "sync_runs", type_="check")
    op.drop_column("sync_runs", "files_unsupported")
