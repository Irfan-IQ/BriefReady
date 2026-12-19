"""The review flag migration preserves existing projects and their trusted context."""

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_existing_project_context_is_reviewed_after_migration() -> None:
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table(
        "projects",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("shared_context", sa.Text(), nullable=False),
    )
    metadata.create_all(engine)

    path = Path(__file__).parents[1] / "alembic" / "versions" / "0014_project_shared_context_reviewed.py"
    spec = importlib.util.spec_from_file_location("project_context_reviewed_migration", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.execute(sa.text("INSERT INTO projects (id, shared_context) VALUES ('p1', 'Existing context')"))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        row = connection.execute(
            sa.text("SELECT shared_context, shared_context_reviewed FROM projects WHERE id = 'p1'")
        ).one()
        assert row == ("Existing context", 1)
        connection.execute(
            sa.text("INSERT INTO projects (id, shared_context) VALUES ('p2', 'New context')")
        )
        assert connection.execute(
            sa.text("SELECT shared_context_reviewed FROM projects WHERE id = 'p2'")
        ).scalar() == 1

    engine.dispose()
