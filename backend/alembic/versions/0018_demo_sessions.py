"""Add users.is_demo and demo_sessions table for isolated demo experiences."""

from alembic import op
import sqlalchemy as sa

revision = "0018_demo_sessions"
down_revision = "0017_clarification_form_standalone"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "demo_sessions",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_demo_sessions_user_id"),
    )
    op.create_index("ix_demo_sessions_user_id", "demo_sessions", ["user_id"], unique=True)
    op.create_index("ix_demo_sessions_expires_at", "demo_sessions", ["expires_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_demo_sessions_expires_at", table_name="demo_sessions")
    op.drop_index("ix_demo_sessions_user_id", table_name="demo_sessions")
    op.drop_table("demo_sessions")
    op.drop_column("users", "is_demo")
