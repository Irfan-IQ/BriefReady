import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Project, ProjectVersion, User
from app.project_versions import ProjectVersionConflict, ProjectVersionService, SnapshotCreateRequest
from app.version_tracking.capture import capture_project_version
from test_version_tracking_snapshots import record


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def test_capture_uses_external_transaction_and_rolls_back(engine):
    with Session(engine) as db:
        user = User(email="capture@example.com", password_hash="test")
        db.add(user)
        db.flush()
        project = Project(user_id=user.id, name="Capture", project_type="software", requirement_ledger=[record()])
        db.add(project)
        db.commit()
        project_id, user_id = project.id, user.id
    with Session(engine) as db:
        project = db.get(Project, project_id)
        capture_project_version(db, project, user_id, trigger="checkpoint", operation_id="op-1")
        assert db.scalar(select(ProjectVersion)) is not None
        db.rollback()
    with Session(engine) as db:
        assert db.scalar(select(ProjectVersion)) is None
        project = db.get(Project, project_id)
        first = capture_project_version(db, project, user_id, trigger="checkpoint", operation_id="op-1")
        assert capture_project_version(db, project, user_id, trigger="checkpoint", operation_id="op-1").id == first.id
        db.commit()
        with pytest.raises(ProjectVersionConflict):
            capture_project_version(db, project, user_id, trigger="checkpoint", operation_id="op-1", ledger=[])


def test_manual_and_automatic_numbering_and_reserved_key(engine):
    with Session(engine) as db:
        user = User(email="numbering@example.com", password_hash="test")
        db.add(user)
        db.flush()
        one = Project(user_id=user.id, name="One", project_type="software", requirement_ledger=[record()])
        two = Project(user_id=user.id, name="Two", project_type="software", requirement_ledger=[record()])
        db.add_all([one, two])
        db.commit()
        manual = ProjectVersionService.create(db, user, one.id, SnapshotCreateRequest(
            title="Manual", snapshot_format="manual_snapshot", schema_version=1, snapshot={"legacy": True}))
        assert manual.version_number == 1
        assert capture_project_version(db, one, user.id, trigger="checkpoint", operation_id="one").version_number == 2
        assert capture_project_version(db, two, user.id, trigger="checkpoint", operation_id="two").version_number == 1
        db.commit()
    with pytest.raises(ValidationError):
        SnapshotCreateRequest(title="Forged", snapshot_format="manual_snapshot", schema_version=1,
                              snapshot={}, idempotency_key="server:forged")
