"""Idempotency table for POST /api/v1/analyses/quick.

Revision ID: 0006_quick_analysis
Revises: 0005_drop_oauth
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_quick_analysis"
down_revision = "0005_drop_oauth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quick_analysis_tokens",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token", sa.String(128), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chat_id", sa.String(36), sa.ForeignKey("chats.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "token", name="ux_quick_analysis_token"),
    )
    op.create_index("ix_quick_analysis_tokens_user_id", "quick_analysis_tokens", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_quick_analysis_tokens_user_id", table_name="quick_analysis_tokens")
    op.drop_table("quick_analysis_tokens")
