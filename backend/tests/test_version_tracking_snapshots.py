from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.project_versions import SnapshotCreateRequest
from app.version_tracking.snapshots import CanonicalSnapshot, build_snapshot, snapshot_digest


def record(stable_id="req-1"):
    return {
        "stable_id": stable_id,
        "requirement": {"id": "r1", "stable_id": stable_id, "category": "feature",
                        "statement": "Online ordering is required.", "status": "confirmed", "confidence": 0.8,
                        "evidence": [{"source_id": "client-1", "quote": "Online ordering", "start": 0, "end": 15}],
                        "modality": "required", "polarity": "positive", "evidence_ids": ["segment-1"],
                        "verification": {"state": "supported", "method": "hybrid"}},
        "lifecycle": "active", "history": [{"analysis_id": "run-1", "change": "new"}],
    }


def test_canonical_snapshot_preserves_evidence_and_is_independent_of_ledger():
    ledger = [record()]
    snapshot = build_snapshot("project-1", "software", ledger)
    digest = snapshot_digest(snapshot)
    ledger[0]["requirement"]["statement"] = "Changed later"
    assert snapshot.requirements[0].statement == "Online ordering is required."
    assert snapshot.requirements[0].evidence[0].quote == "Online ordering"
    assert snapshot.requirements[0].last_event["analysis_id"] == "run-1"
    assert snapshot_digest(CanonicalSnapshot.model_validate(snapshot.model_dump(mode="json"))) == digest
    other = record("req-2")
    assert snapshot_digest(build_snapshot("project-1", "software", [record(), other])) == snapshot_digest(
        build_snapshot("project-1", "software", [other, record()]))


def test_canonical_snapshot_validates_identity_and_relationships():
    with pytest.raises(ValidationError):
        build_snapshot("project-1", "software", [record("bad id")])
    with pytest.raises(ValidationError):
        build_snapshot("project-1", "software", [record(), record()])
    broken = record()
    broken["conflicts_with"] = ["unknown"]
    with pytest.raises(ValidationError):
        build_snapshot("project-1", "software", [broken])
    broken = record()
    broken["requirement"]["evidence"][0]["end"] = 0
    with pytest.raises(ValidationError):
        build_snapshot("project-1", "software", [broken])


def test_manual_format_stays_valid_but_canonical_format_is_reserved():
    legacy = SnapshotCreateRequest(title="old", snapshot_format="manual_snapshot", schema_version=1,
                                   snapshot={"requirements": deepcopy([record()])})
    assert legacy.snapshot_format == "manual_snapshot"
    with pytest.raises(ValidationError):
        SnapshotCreateRequest(title="forged", snapshot_format="project_requirement_ledger", schema_version=1,
                              snapshot={"project_id": "project-1", "requirements": []})


def test_oversized_canonical_snapshot_fails_without_truncating_requirements():
    large = record()
    large["requirement"]["statement"] = "x" * (2 * 1024 * 1024)
    with pytest.raises(ValidationError):
        build_snapshot("project-1", "software", [large])
