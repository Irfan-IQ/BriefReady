"""Record whether shared project context has been reviewed by its owner.

Revision ID: 0014_project_context_reviewed
Revises: 0013_project_requirement_ledger
"""

from alembic import op
import sqlalchemy as sa


revision = "0014_project_context_reviewed"
down_revision = "0013_project_requirement_ledger"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("shared_context_reviewed", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("projects", "shared_context_reviewed")
