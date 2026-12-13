"""Allow user-owned chats without projects.

Revision ID: 0009_standalone_chats
Revises: 0008_project_metadata_state
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_standalone_chats"
down_revision = "0008_project_metadata_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("chats") as batch:
        batch.add_column(sa.Column("user_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key("fk_chats_user_id_users", "users", ["user_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_chats_user_id", "chats", ["user_id"])
    op.execute("UPDATE chats SET user_id = projects.user_id FROM projects WHERE chats.project_id = projects.id")
    with op.batch_alter_table("chats") as batch:
        batch.alter_column("project_id", existing_type=sa.String(length=36), nullable=True)
    with op.batch_alter_table("quick_analysis_tokens") as batch:
        batch.alter_column("project_id", existing_type=sa.String(length=36), nullable=True)


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM chats WHERE project_id IS NULL LIMIT 1")).first():
        raise RuntimeError("Standalone chats must be exported before downgrading")
    with op.batch_alter_table("quick_analysis_tokens") as batch:
        batch.alter_column("project_id", existing_type=sa.String(length=36), nullable=False)
    with op.batch_alter_table("chats") as batch:
        batch.alter_column("project_id", existing_type=sa.String(length=36), nullable=False)
    op.drop_index("ix_chats_user_id", table_name="chats")
    with op.batch_alter_table("chats") as batch:
        batch.drop_constraint("fk_chats_user_id_users", type_="foreignkey")
        batch.drop_column("user_id")
