import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.analysis.project_ledger import ProjectRequirementRecord
from app.db import Base
from app.models import Project, ProjectVersion, User
from app.project_versions import ProjectVersionConflict, ProjectVersionService, SnapshotCreateRequest
from app.schemas import ExtractedRequirement, RequirementCategory, RequirementStatus
from app.version_tracking.snapshots import capture_project_version, is_canonical_snapshot


def _ledger(statement: str) -> list[dict]:
    req = ExtractedRequirement(
        id="st-1",
        stable_id="st-1",
        category=RequirementCategory.FEATURE,
        statement=statement,
        status=RequirementStatus.CONFIRMED,
        confidence=0.9,
        evidence=[{"source_id": "client_request", "quote": statement, "start": 0, "end": len(statement)}],
        modality="required",
        polarity="positive",
        verification={"state": "supported", "method": "hybrid"},
    )
    return [ProjectRequirementRecord(stable_id="st-1", requirement=req, lifecycle="active", history=[]).model_dump(mode="json")]


def test_transaction_aware_capture_rollback_idempotency_and_numbering():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(email="cap@example.com", password_hash="x")
            db.add(user)
            db.flush()
            p1 = Project(user_id=user.id, name="P1", project_type="software", requirement_ledger=_ledger("Support login."))
            p2 = Project(user_id=user.id, name="P2", project_type="software", requirement_ledger=_ledger("Support search."))
            db.add_all([p1, p2])
            db.commit()

            # 1. Rollback leaves no version persisted
            v_roll = capture_project_version(
                db, project=p1, user_id=user.id, trigger="initial_analysis", operation_id="op-rollback"
            )
            assert v_roll.version_number == 1
            db.rollback()
            assert db.scalars(select(ProjectVersion).where(ProjectVersion.project_id == p1.id)).all() == []

            # 2. Commit persists version inside caller transaction
            v1 = capture_project_version(
                db, project=p1, user_id=user.id, trigger="initial_analysis", operation_id="op-1"
            )
            db.commit()
            assert is_canonical_snapshot(v1) is True
            assert v1.version_number == 1

            # 3. Idempotent replay returns same version
            v1_replay = capture_project_version(
                db, project=p1, user_id=user.id, trigger="initial_analysis", operation_id="op-1"
            )
            assert v1_replay.id == v1.id

            # 4. Same operation_id with different content raises conflict
            p1.requirement_ledger = _ledger("Support OAuth login.")
            with pytest.raises(ProjectVersionConflict):
                capture_project_version(
                    db, project=p1, user_id=user.id, trigger="initial_analysis", operation_id="op-1"
                )
            db.rollback()

            # 5. Independent numbering on p2 + manual snapshot compatibility on p1
            v_p2 = capture_project_version(
                db, project=p2, user_id=user.id, trigger="initial_analysis", operation_id="op-p2"
            )
            db.commit()
            assert v_p2.version_number == 1

            v_manual = ProjectVersionService.create(
                db,
                user,
                p1.id,
                SnapshotCreateRequest(
                    title="Manual",
                    snapshot_format="manual_snapshot",
                    schema_version=1,
                    snapshot={"note": "manual"},
                ),
            )
            assert v_manual.version_number == 2
            assert is_canonical_snapshot(v_manual) is False
    finally:
        engine.dispose()
