import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect

from app.db import Base
from app import models as _models  # noqa: F401


def test_gmail_migration_creates_its_tables():
    engine = create_engine("sqlite:///:memory:")
    gmail_names = {"gmail_connections", "gmail_oauth_states", "gmail_imports", "gmail_drafts"}
    Base.metadata.create_all(engine, tables=[table for table in Base.metadata.tables.values() if table.name not in gmail_names])
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0003_gmail_connector.py"
    spec = importlib.util.spec_from_file_location("gmail_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    try:
        with engine.begin() as connection:
            migration.op = Operations(MigrationContext.configure(connection))
            migration.upgrade()
            assert gmail_names <= set(inspect(connection).get_table_names())
    finally:
        engine.dispose()
