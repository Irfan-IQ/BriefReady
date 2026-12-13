"""Track inferred project metadata and explicit user decisions.

Revision ID: 0008_project_metadata
Revises: 0007_project_creation
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_project_metadata"
down_revision = "0007_project_creation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("metadata_state", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("projects", "metadata_state")
