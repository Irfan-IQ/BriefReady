"""Add immutable project-level snapshots."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0012_project_versions"
down_revision = "0011_clarification_submission_limits"
branch_labels = None
depends_on = None


def _json():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "project_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("snapshot_format", sa.String(80), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("snapshot_json", _json(), nullable=False),
        sa.Column("content_digest", sa.String(64), nullable=False),
        sa.Column("source_metadata", _json(), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("idempotency_digest", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "version_number", name="uq_project_version_number"),
        sa.UniqueConstraint("project_id", "idempotency_key", name="uq_project_version_idempotency"),
        sa.CheckConstraint("version_number > 0", name="ck_project_version_positive_number"),
        sa.CheckConstraint("schema_version > 0", name="ck_project_version_positive_schema"),
    )
    op.create_index("ix_project_versions_project_id", "project_versions", ["project_id"])
    op.create_index("ix_project_versions_created_by_user_id", "project_versions", ["created_by_user_id"])


def downgrade() -> None:
    op.drop_table("project_versions")
