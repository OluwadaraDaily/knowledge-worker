"""Force one full sync so owned Docs that are shared get indexed.

Shared Docs used to be skipped. Change feeds have already moved past them, so only a full
sync can find them. Clearing the bookmark is safe: the next sync just does a full listing.
"""

from alembic import op

revision = "0021_resync_for_owned_shared_docs"
down_revision = "0020_count_unsupported_files"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE sync_states SET change_page_token = NULL")


def downgrade() -> None:
    # Nothing to restore: a missing bookmark only means the next sync is a full one.
    pass
