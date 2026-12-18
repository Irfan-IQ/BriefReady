import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.analysis.project_ledger import ProjectRequirementRecord
from app.db import Base, get_db
from app.main import app
from app.models import ProjectVersion
from app.project_versions import SnapshotValidationError
from app.schemas import ExtractedRequirement, RequirementCategory, RequirementStatus
from app.version_tracking.contracts import (
    CANONICAL_SCHEMA_VERSION,
    CANONICAL_SNAPSHOT_FORMAT,
    CanonicalLedgerSnapshot,
)
from app.version_tracking.snapshots import (
    build_canonical_snapshot,
    is_canonical_snapshot,
    validate_canonical_snapshot,
)


def _rec(stable_id: str, statement: str, lifecycle: str = "active", conflicts_with=None, superseded_by=None):
    req = ExtractedRequirement(
        id=stable_id,
        stable_id=stable_id,
        category=RequirementCategory.FEATURE,
        statement=statement,
        status=RequirementStatus.CONFIRMED,
        confidence=0.9,
        evidence=[{"source_id": "client_request", "quote": statement, "start": 0, "end": len(statement)}],
        modality="required",
        polarity="positive",
        verification={"state": "supported", "method": "hybrid"},
    )
    return ProjectRequirementRecord(
        stable_id=stable_id,
        requirement=req,
        lifecycle=lifecycle,
        conflicts_with=conflicts_with or [],
        superseded_by=superseded_by,
        history=[{"analysis_id": "a1", "requirement_id": stable_id, "statement": statement, "status": "confirmed", "evidence": [], "change": "new"}],
    ).model_dump(mode="json")


def test_canonical_snapshot_deterministic_and_valid():
    r2 = _rec("st-2", "Support UPI.", conflicts_with=["st-1"])
    r1 = _rec("st-1", "Support cards.", lifecycle="superseded", superseded_by="st-2")
    snap_a = build_canonical_snapshot(project_id="p1", project_type="software", ledger_snapshot=[r2, r1])
    snap_b = build_canonical_snapshot(project_id="p1", project_type="software", ledger_snapshot=[r1, r2])
    assert snap_a.model_dump(mode="json") == snap_b.model_dump(mode="json")
    assert [r.stable_id for r in snap_a.requirements] == ["st-1", "st-2"]
    assert snap_a.requirements[0].superseded_by == "st-2"
    assert snap_a.requirements[1].evidence[0].quote == "Support UPI."

    validated = validate_canonical_snapshot(snap_a.model_dump(mode="json"), expected_project_id="p1")
    assert validated == snap_a
    with pytest.raises(SnapshotValidationError):
        validate_canonical_snapshot(snap_a.model_dump(mode="json"), expected_project_id="other")


def test_canonical_snapshot_rejects_broken_relationships_and_duplicates():
    bad_dup = {
        "project_id": "p1",
        "project_type": "software",
        "requirements": [
            {
                "stable_id": "st-1",
                "statement": "A",
                "category": "feature",
                "status": "confirmed",
                "lifecycle": "active",
            },
            {
                "stable_id": "st-1",
                "statement": "B",
                "category": "feature",
                "status": "confirmed",
                "lifecycle": "active",
            },
        ],
    }
    with pytest.raises(ValueError):
        CanonicalLedgerSnapshot.model_validate(bad_dup)

    bad_ref = {
        "project_id": "p1",
        "project_type": "software",
        "requirements": [
            {
                "stable_id": "st-1",
                "statement": "A",
                "category": "feature",
                "status": "confirmed",
                "lifecycle": "superseded",
                "superseded_by": "missing-id",
            }
        ],
    }
    with pytest.raises(ValueError):
        CanonicalLedgerSnapshot.model_validate(bad_ref)


def test_forged_canonical_snapshot_rejected_and_is_canonical_check():
    manual_fake = ProjectVersion(
        project_id="p1",
        created_by_user_id="u1",
        version_number=1,
        title="Fake",
        snapshot_format=CANONICAL_SNAPSHOT_FORMAT,
        schema_version=CANONICAL_SCHEMA_VERSION,
        snapshot_json={"project_id": "p1", "project_type": "software", "requirements": []},
        content_digest="x" * 64,
        source_metadata={"capture_authority": "client"},
    )
    assert is_canonical_snapshot(manual_fake) is False

    server_snap = ProjectVersion(
        project_id="p1",
        created_by_user_id="u1",
        version_number=2,
        title="Real",
        snapshot_format=CANONICAL_SNAPSHOT_FORMAT,
        schema_version=CANONICAL_SCHEMA_VERSION,
        snapshot_json={"project_id": "p1", "project_type": "software", "requirements": []},
        content_digest="y" * 64,
        source_metadata={"capture_authority": "server"},
    )
    assert is_canonical_snapshot(server_snap) is True

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            assert client.post("/auth/signup", json={"email": "snap@example.com", "password": "Password123!"}).status_code == 201
            p_id = client.post("/api/v1/projects", json={"name": "S", "project_type": "software"}).json()["id"]
            forged = client.post(
                f"/api/v1/projects/{p_id}/versions",
                json={
                    "title": "Forged canonical",
                    "snapshot_format": CANONICAL_SNAPSHOT_FORMAT,
                    "schema_version": CANONICAL_SCHEMA_VERSION,
                    "snapshot": {"project_id": p_id, "project_type": "software", "requirements": []},
                },
            )
            assert forged.status_code == 422
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
