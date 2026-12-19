"""Allow clarification forms to live on standalone chats (no parent project)."""

from alembic import op
import sqlalchemy as sa

revision = "0015_clarification_form_standalone"
down_revision = "0014_clarification_applications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("clarification_forms") as batch:
        batch.alter_column("project_id", existing_type=sa.String(length=36), nullable=True)
        batch.add_column(sa.Column("chat_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_clarification_forms_chat_id_chats",
            "chats",
            ["chat_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_index("ix_clarification_forms_chat_id", ["chat_id"])


def downgrade() -> None:
    with op.batch_alter_table("clarification_forms") as batch:
        batch.drop_index("ix_clarification_forms_chat_id")
        batch.drop_constraint("fk_clarification_forms_chat_id_chats", type_="foreignkey")
        batch.drop_column("chat_id")
        batch.alter_column("project_id", existing_type=sa.String(length=36), nullable=False)
