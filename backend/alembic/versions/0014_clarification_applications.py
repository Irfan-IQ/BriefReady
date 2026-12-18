"""Add durable clarification_form_applications tracking table."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0014_clarification_applications"
down_revision = "0013_project_requirement_ledger"
branch_labels = None
depends_on = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "clarification_form_applications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("submission_id", sa.String(length=36), nullable=False),
        sa.Column("form_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("requested_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("selected_question_ids", json_type, nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("selection_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("ledger_baseline_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("attempt_id", sa.String(length=36), nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resulting_analysis_run_id", sa.String(length=36), nullable=True),
        sa.Column("result_summary", json_type, nullable=False),
        sa.Column("evidence_manifest", json_type, nullable=False),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["form_id"], ["clarification_forms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["resulting_analysis_run_id"], ["analysis_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["submission_id"], ["clarification_form_submissions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("submission_id", "idempotency_key", name="uq_clarification_application_idempotency"),
    )
    op.create_index(
        "ix_clarification_form_applications_submission_id",
        "clarification_form_applications",
        ["submission_id"],
        unique=False,
    )
    op.create_index(
        "ix_clarification_form_applications_form_id",
        "clarification_form_applications",
        ["form_id"],
        unique=False,
    )
    op.create_index(
        "ix_clarification_form_applications_project_id",
        "clarification_form_applications",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_clarification_form_applications_requested_by_user_id",
        "clarification_form_applications",
        ["requested_by_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_clarification_form_applications_status",
        "clarification_form_applications",
        ["status"],
        unique=False,
    )
    op.create_index(
        "uq_clarification_application_completed_submission",
        "clarification_form_applications",
        ["submission_id"],
        unique=True,
        postgresql_where=sa.text("status = 'completed'"),
        sqlite_where=sa.text("status = 'completed'"),
    )


def downgrade() -> None:
    op.drop_index("uq_clarification_application_completed_submission", table_name="clarification_form_applications")
    op.drop_index("ix_clarification_form_applications_status", table_name="clarification_form_applications")
    op.drop_index("ix_clarification_form_applications_requested_by_user_id", table_name="clarification_form_applications")
    op.drop_index("ix_clarification_form_applications_project_id", table_name="clarification_form_applications")
    op.drop_index("ix_clarification_form_applications_form_id", table_name="clarification_form_applications")
    op.drop_index("ix_clarification_form_applications_submission_id", table_name="clarification_form_applications")
    op.drop_table("clarification_form_applications")
