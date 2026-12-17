"""Persistent client clarification forms.

Revision ID: 0010_clarification_forms
Revises: 0009_standalone_chats
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0010_clarification_forms"
down_revision = "0009_standalone_chats"
branch_labels = None
depends_on = None


def _json():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "clarification_forms",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False), sa.Column("description", sa.Text(), nullable=False),
        sa.Column("brief_summary", sa.Text(), nullable=False), sa.Column("status", sa.String(20), nullable=False),
        sa.Column("public_token_digest", sa.String(64), nullable=True), sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("published_at", sa.DateTime(timezone=True)), sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)), sa.Column("source_metadata", _json(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("public_token_digest", name="uq_clarification_form_token_digest"),
    )
    op.create_index("ix_clarification_forms_project_id", "clarification_forms", ["project_id"])
    op.create_index("ix_clarification_forms_created_by_user_id", "clarification_forms", ["created_by_user_id"])
    op.create_index("ix_clarification_forms_status", "clarification_forms", ["status"])
    op.create_index("ix_clarification_forms_public_token_digest", "clarification_forms", ["public_token_digest"])
    op.create_table(
        "clarification_form_questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("form_id", sa.String(36), sa.ForeignKey("clarification_forms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False), sa.Column("question_type", sa.String(30), nullable=False),
        sa.Column("description", sa.Text()), sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False), sa.Column("options", _json(), nullable=False),
        sa.Column("validation_config", _json(), nullable=False), sa.Column("source_metadata", _json(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("form_id", "display_order", name="uq_clarification_question_order"),
    )
    op.create_index("ix_clarification_form_questions_form_id", "clarification_form_questions", ["form_id"])
    op.create_table(
        "clarification_form_submissions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("form_id", sa.String(36), sa.ForeignKey("clarification_forms.id", ondelete="CASCADE"), nullable=False),
        sa.Column("respondent_name", sa.String(200)), sa.Column("respondent_email", sa.String(320)), sa.Column("idempotency_key", sa.String(128)),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False), sa.Column("review_status", sa.String(20), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)), sa.Column("reviewed_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("developer_note", sa.Text()),
        sa.UniqueConstraint("form_id", "idempotency_key", name="uq_clarification_submission_idempotency"),
    )
    op.create_index("ix_clarification_form_submissions_form_id", "clarification_form_submissions", ["form_id"])
    op.create_index("ix_clarification_form_submissions_submitted_at", "clarification_form_submissions", ["submitted_at"])
    op.create_index("ix_clarification_form_submissions_review_status", "clarification_form_submissions", ["review_status"])
    op.create_table(
        "clarification_form_answers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("submission_id", sa.String(36), sa.ForeignKey("clarification_form_submissions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("clarification_form_questions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("answer_value", _json(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("submission_id", "question_id", name="uq_clarification_answer_question"),
    )
    op.create_index("ix_clarification_form_answers_submission_id", "clarification_form_answers", ["submission_id"])
    op.create_index("ix_clarification_form_answers_question_id", "clarification_form_answers", ["question_id"])


def downgrade() -> None:
    op.drop_table("clarification_form_answers")
    op.drop_table("clarification_form_submissions")
    op.drop_table("clarification_form_questions")
    op.drop_table("clarification_forms")
