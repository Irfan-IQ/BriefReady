"""Add shared_context column to projects.

Revision ID: 0002_project_shared_context
Revises: 0001_initial_platform
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_project_shared_context"
down_revision = "0001_initial_platform"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("shared_context", sa.Text(), nullable=False, server_default=""),
    )
    op.alter_column("projects", "shared_context", server_default=None)


def downgrade() -> None:
    op.drop_column("projects", "shared_context")
