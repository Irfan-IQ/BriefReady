"""An existing project and chat survive the additive ledger migration."""

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_project_ledger_migration_preserves_existing_rows():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table("projects", metadata, sa.Column("id", sa.String(36), primary_key=True),
             sa.Column("name", sa.String(120), nullable=False))
    sa.Table("chats", metadata, sa.Column("id", sa.String(36), primary_key=True),
             sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id")))
    metadata.create_all(engine)
    path = Path(__file__).parents[1] / "alembic" / "versions" / "0013_project_requirement_ledger.py"
    spec = importlib.util.spec_from_file_location("project_ledger_migration", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with engine.begin() as connection:
        connection.execute(sa.text("INSERT INTO projects(id,name) VALUES ('p1','Existing')"))
        connection.execute(sa.text("INSERT INTO chats(id,project_id) VALUES ('c1','p1')"))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        assert connection.execute(sa.text("SELECT requirement_ledger FROM projects WHERE id='p1'")).scalar() == "[]"
        assert connection.execute(sa.text("SELECT project_id FROM chats WHERE id='c1'")).scalar() == "p1"
