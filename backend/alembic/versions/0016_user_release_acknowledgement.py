"""Persist the product release acknowledged by each account."""

from alembic import op
import sqlalchemy as sa

revision = "0016_user_release_ack"
down_revision = "0015_merge_0014_heads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_seen_release", sa.String(120), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "last_seen_release")
