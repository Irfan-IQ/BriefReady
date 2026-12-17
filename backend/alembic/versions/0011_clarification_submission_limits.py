"""Add bounded per-form clarification submission limits.

Existing forms are backfilled to one submission. Historical submissions are
not removed; developers can raise the limit while a form remains a draft.
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_clarification_submission_limits"
down_revision = "0010_clarification_forms"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("clarification_forms", sa.Column("max_submissions", sa.Integer(), nullable=False, server_default="1"))
    op.execute(sa.text("""
        UPDATE clarification_forms
        SET max_submissions = CASE
            WHEN (SELECT COUNT(*) FROM clarification_form_submissions s WHERE s.form_id = clarification_forms.id) > 1
            THEN (SELECT COUNT(*) FROM clarification_form_submissions s WHERE s.form_id = clarification_forms.id)
            ELSE 1
        END
    """))
    op.alter_column("clarification_forms", "max_submissions", server_default=None)


def downgrade() -> None:
    op.drop_column("clarification_forms", "max_submissions")
