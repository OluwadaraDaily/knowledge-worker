"""Create demo chat usage: demo caps counted in Postgres, so they survive restarts."""

import sqlalchemy as sa

from alembic import op

revision = "0023_create_demo_chat_usage"
down_revision = "0022_create_picked_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "demo_chat_usage",
        sa.Column("bucket", sa.String(255), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("window_ends_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_demo_chat_usage_window_ends_at", "demo_chat_usage", ["window_ends_at"])


def downgrade() -> None:
    op.drop_table("demo_chat_usage")
