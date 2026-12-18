"""Persist a project-level requirement snapshot without altering historical runs."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0013_project_requirement_ledger"
down_revision = "0012_project_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("requirement_ledger",
                                        sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
                                        nullable=False, server_default=sa.text("'[]'")))


def downgrade() -> None:
    op.drop_column("projects", "requirement_ledger")
