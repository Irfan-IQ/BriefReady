from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.analysis.project_ledger import ProjectRequirementRecord
from app.db import Base
from app.models import Project, ProjectVersion, User
from app.project_versions import ProjectVersionService, SnapshotCreateRequest
from app.schemas import ExtractedRequirement, RequirementCategory, RequirementStatus
from app.version_tracking.snapshots import capture_if_meaningful_change, is_canonical_snapshot


def _rec(
    stable_id: str,
    statement: str,
    *,
    status: RequirementStatus = RequirementStatus.CONFIRMED,
    lifecycle: str = "active",
    modality: str = "required",
    polarity: str = "positive",
    ver_state: str = "supported",
    analysis_id: str = "a1",
):
    req = ExtractedRequirement(
        id=stable_id,
        stable_id=stable_id,
        category=RequirementCategory.FEATURE,
        statement=statement,
        status=status,
        confidence=0.9,
        evidence=[] if status == RequirementStatus.MISSING else [{"source_id": "client_request", "quote": statement, "start": 0, "end": len(statement)}],
        modality=modality,
        polarity=polarity,
        verification={"state": ver_state, "method": "hybrid"},
    )
    return ProjectRequirementRecord(
        stable_id=stable_id,
        requirement=req,
        lifecycle=lifecycle,
        history=[{"analysis_id": analysis_id, "requirement_id": stable_id, "statement": statement, "status": status.value, "evidence": [], "change": "new"}],
    ).model_dump(mode="json")


def test_meaningful_change_policy_baseline_noop_reordering_and_manual_snapshots():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(email="pol@example.com", password_hash="x")
            db.add(user)
            db.flush()

            # 1. Empty project -> no version created
            empty_p = Project(user_id=user.id, name="Empty", project_type="software", requirement_ledger=[])
            db.add(empty_p)
            db.flush()
            assert capture_if_meaningful_change(
                db, project=empty_p, user_id=user.id, trigger="initial_analysis", operation_id="op-e"
            ) is None

            # 2. Existing populated project without version history -> captures baseline + new version
            pre = [_rec("st-1", "Support login.")]
            post = [_rec("st-1", "Support login."), _rec("st-2", "Budget is 50000 INR.")]
            existing_p = Project(user_id=user.id, name="Existing", project_type="software", requirement_ledger=post)
            db.add(existing_p)
            db.flush()
            v2 = capture_if_meaningful_change(
                db,
                project=existing_p,
                user_id=user.id,
                trigger="subsequent_analysis",
                operation_id="op-2",
                pre_mutation_ledger=pre,
            )
            db.commit()
            assert v2 is not None
            versions = db.scalars(
                select(ProjectVersion).where(ProjectVersion.project_id == existing_p.id).order_by(ProjectVersion.version_number)
            ).all()
            assert len(versions) == 2
            assert versions[0].source_metadata["baseline"] is True
            assert versions[1].version_number == 2

            # 3. Manual snapshot in between is ignored by canonical comparison
            ProjectVersionService.create(
                db,
                user,
                existing_p.id,
                SnapshotCreateRequest(title="Manual note", snapshot_format="manual_snapshot", schema_version=1, snapshot={"a": 1}),
            )

            # 4. Reordering + different analysis_id / repeated evidence -> no-op (returns None)
            existing_p.requirement_ledger = [
                _rec("st-2", "Budget is 50000 INR.", analysis_id="a99"),
                _rec("st-1", "Support login.", analysis_id="a99"),
            ]
            assert capture_if_meaningful_change(
                db, project=existing_p, user_id=user.id, trigger="subsequent_analysis", operation_id="op-noop"
            ) is None

            # 5. Lifecycle change -> creates v4 (after manual v3)
            existing_p.requirement_ledger = [
                _rec("st-1", "Support login.", lifecycle="review"),
                _rec("st-2", "Budget is 50000 INR."),
            ]
            v4 = capture_if_meaningful_change(
                db, project=existing_p, user_id=user.id, trigger="requirement_review", operation_id="op-4"
            )
            db.commit()
            assert v4 is not None
            assert v4.version_number == 4
            assert is_canonical_snapshot(v4) is True

            # 6. Status transition -> creates v5
            existing_p.requirement_ledger = [
                _rec("st-1", "Support login.", status=RequirementStatus.UNCLEAR, lifecycle="review"),
                _rec("st-2", "Budget is 50000 INR."),
            ]
            v5 = capture_if_meaningful_change(
                db, project=existing_p, user_id=user.id, trigger="subsequent_analysis", operation_id="op-5"
            )
            db.commit()
            assert v5 is not None
            assert v5.version_number == 5
    finally:
        engine.dispose()
