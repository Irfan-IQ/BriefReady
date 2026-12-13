"""Check the additive migration against representative pre-change records."""

import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa


def test_existing_project_chat_and_token_survive_migration() -> None:
    engine = sa.create_engine("sqlite://")
    meta = sa.MetaData()
    sa.Table("users", meta, sa.Column("id", sa.String(36), primary_key=True))
    sa.Table("projects", meta, sa.Column("id", sa.String(36), primary_key=True),
             sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id")))
    sa.Table("chats", meta, sa.Column("id", sa.String(36), primary_key=True),
             sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=False))
    sa.Table("quick_analysis_tokens", meta, sa.Column("id", sa.String(36), primary_key=True),
             sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=False))
    meta.create_all(engine)
    path = Path(__file__).parents[1] / "alembic" / "versions" / "0009_standalone_chats.py"
    spec = importlib.util.spec_from_file_location("standalone_migration", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO users(id) VALUES ('user-1')"))
        conn.execute(sa.text("INSERT INTO projects(id,user_id) VALUES ('project-1','user-1')"))
        conn.execute(sa.text("INSERT INTO chats(id,project_id) VALUES ('chat-1','project-1')"))
        conn.execute(sa.text("INSERT INTO quick_analysis_tokens(id,project_id) VALUES ('token-1','project-1')"))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        chat = conn.execute(sa.text("SELECT project_id,user_id FROM chats WHERE id='chat-1'")).one()
        assert chat == ("project-1", "user-1")
        conn.execute(sa.text("INSERT INTO chats(id,project_id,user_id) VALUES ('chat-2',NULL,'user-1')"))
        assert conn.execute(sa.text("SELECT project_id FROM quick_analysis_tokens WHERE id='token-1'")).scalar() == "project-1"
        assert conn.execute(sa.text("SELECT COUNT(*) FROM projects")).scalar() == 1
