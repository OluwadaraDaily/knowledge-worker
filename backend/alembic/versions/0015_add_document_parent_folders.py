"""Store Drive parent folder IDs for metadata retrieval."""

import sqlalchemy as sa

from alembic import op

revision = "0015_add_document_parent_folders"
down_revision = "0014_add_chunk_full_text_search"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("parent_folder_ids", sa.JSON(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("documents", "parent_folder_ids")
