from copy import deepcopy

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Project, ProjectVersion, User
from app.project_versions import ProjectVersionService, SnapshotCreateRequest
from app.version_tracking.capture import capture_if_meaningful
from app.version_tracking.snapshots import build_snapshot, semantic_fingerprint
from test_version_tracking_snapshots import record


def test_fingerprint_ignores_repeated_evidence_and_order_but_tracks_scope():
    first = record("a")
    second = record("b")
    second["requirement"]["statement"] = "Use UPI payment."
    left = build_snapshot("p", "software", [first, second])
    changed = deepcopy([second, first])
    changed[1]["requirement"]["confidence"] = 0.1
    changed[1]["requirement"]["evidence"].append(changed[1]["requirement"]["evidence"][0])
    changed[1]["history"].append({"change": "unchanged"})
    assert semantic_fingerprint(left) == semantic_fingerprint(build_snapshot("p", "software", changed))
    changed[1]["lifecycle"] = "review"
    assert semantic_fingerprint(left) != semantic_fingerprint(build_snapshot("p", "software", changed))
    changed[1]["lifecycle"] = "active"
    changed[1]["requirement"]["statement"] = "No online ordering is required."
    assert semantic_fingerprint(left) != semantic_fingerprint(build_snapshot("p", "software", changed))


def test_meaningful_capture_skips_empty_and_manual_latest():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(email="policy@example.com", password_hash="test")
            db.add(user)
            db.flush()
            project = Project(user_id=user.id, name="Policy", project_type="software", requirement_ledger=[])
            db.add(project)
            db.commit()
            assert capture_if_meaningful(db, project, user.id, trigger="baseline", operation_id="empty") is None
            state = [record()]
            project.requirement_ledger = state
            assert capture_if_meaningful(db, project, user.id, trigger="baseline", operation_id="baseline") is not None
            db.commit()
            ProjectVersionService.create(db, user, project.id, SnapshotCreateRequest(
                title="Manual", snapshot_format="manual_snapshot", schema_version=1, snapshot={"x": 1}))
            repeated = deepcopy(state)
            repeated[0]["history"].append({"change": "unchanged"})
            assert capture_if_meaningful(db, project, user.id, trigger="project_analysis", operation_id="repeat",
                                         ledger=repeated) is None
            changed = deepcopy(state)
            changed[0]["requirement"]["status"] = "unclear"
            assert capture_if_meaningful(db, project, user.id, trigger="project_analysis", operation_id="changed",
                                         ledger=changed).version_number == 3
            db.commit()
            assert len(db.scalars(select(ProjectVersion)).all()) == 3
    finally:
        engine.dispose()
