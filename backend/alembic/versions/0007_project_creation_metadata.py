"""Project creation metadata and text context file references.

Revision ID: 0007_project_creation
Revises: 0006_quick_analysis
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_project_creation"
down_revision = "0006_quick_analysis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("client_name", sa.String(120), nullable=True))
    op.add_column("projects", sa.Column("project_type", sa.String(20), nullable=False, server_default="unknown"))
    op.add_column("projects", sa.Column("deadline", sa.Date(), nullable=True))
    op.add_column("projects", sa.Column("context_files", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("projects", "context_files")
    op.drop_column("projects", "deadline")
    op.drop_column("projects", "project_type")
    op.drop_column("projects", "client_name")
