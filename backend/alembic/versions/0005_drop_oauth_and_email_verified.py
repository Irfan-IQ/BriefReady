"""Drop oauth_identities table and users.email_verified_at column.

Google OAuth sign-in and email verification were removed; this revision drops
their remaining schema. Any pre-existing unverified users become implicitly
verified by column absence (no data backfill).

Revision ID: 0005_drop_oauth_and_email_verified
Revises: 0004_auth
"""

from alembic import op
import sqlalchemy as sa

revision = "0005_drop_oauth_and_email_verified"
down_revision = "0004_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_oauth_identities_user_id", table_name="oauth_identities")
    op.drop_table("oauth_identities")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("email_verified_at")


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "oauth_identities",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider", "subject", name="ux_oauth_identity"),
    )
    op.create_index("ix_oauth_identities_user_id", "oauth_identities", ["user_id"])
