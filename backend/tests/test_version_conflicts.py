import asyncio

from app.version_tracking.comparison import compare_canonical_snapshots
from app.version_tracking.conflicts import detect_conflicts
from app.version_tracking.contracts import (
    CANONICAL_SCHEMA_VERSION,
    CANONICAL_SNAPSHOT_FORMAT,
    CanonicalLedgerSnapshot,
    CanonicalRequirementSnapshot,
    CanonicalVerificationSummary,
    VersionReference,
)


def _vref(vid: str, num: int) -> VersionReference:
    return VersionReference(
        version_id=vid,
        version_number=num,
        title=f"v{num}",
        snapshot_format=CANONICAL_SNAPSHOT_FORMAT,
        schema_version=CANONICAL_SCHEMA_VERSION,
        content_digest="d" * 64,
    )


def _req(
    sid: str,
    stmt: str,
    *,
    category: str = "feature",
    lifecycle: str = "active",
    modality: str = "required",
    polarity: str = "positive",
    conflicts_with=None,
    superseded_by=None,
) -> CanonicalRequirementSnapshot:
    return CanonicalRequirementSnapshot(
        stable_id=sid,
        statement=stmt,
        category=category,
        status="confirmed",
        lifecycle=lifecycle,
        modality=modality,
        polarity=polarity,
        conflicts_with=conflicts_with or [],
        superseded_by=superseded_by,
        verification=CanonicalVerificationSummary(state="supported", method="hybrid"),
    )


def test_intentional_revision_and_compatible_requirements_not_flagged_as_conflicts():
    base = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[_req("st-budget", "Maximum budget is INR 50,000.", category="constraint")],
    )
    target = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("st-budget", "Maximum budget is INR 40,000.", category="constraint"),
            _req("st-pg", "Use PostgreSQL for persistent storage."),
            _req("st-redis", "Use Redis for caching."),
            _req("st-mob", "Mobile support is required."),
            _req("st-desk", "Desktop support is required."),
            _req("st-auth", "User authentication is required.", modality="required"),
            _req("st-sso", "Google sign-in is optional.", modality="optional"),
            _req("st-dl1", "Preferred launch date is 2027-04-01.", category="deadline", modality="preferred"),
            _req("st-dl2", "Mandatory final deadline is 2027-06-01.", category="deadline", modality="required"),
        ],
    )
    res = asyncio.run(
        compare_canonical_snapshots(
            project_id="p1",
            base_version=_vref("v1", 1),
            target_version=_vref("v2", 2),
            base_snapshot=base,
            target_snapshot=target,
        )
    )
    assert res.conflicts == []
    assert res.summary.unresolved_conflicts == 0


def test_unresolved_contradictions_and_resolved_conflicts():
    target = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("st-o1", "Online ordering is mandatory.", polarity="positive", modality="required"),
            _req("st-o2", "Online ordering is not allowed.", polarity="negative", modality="prohibited"),
            _req("st-b1", "Maximum budget is 30000 INR.", category="constraint"),
            _req("st-b2", "Minimum budget is 60000 INR.", category="constraint"),
            _req("st-r1", "Old choice.", lifecycle="superseded", conflicts_with=["st-r2"], superseded_by="st-r2"),
            _req("st-r2", "New choice.", lifecycle="active"),
        ],
    )
    conflicts = asyncio.run(detect_conflicts(base=target, target=target, changes=[]))
    types = {c.conflict_type: c for c in conflicts}
    assert "deterministic_incompatibility" in types
    assert "resolved_conflict" in types
    assert types["resolved_conflict"].status == "resolved"
    unresolved = [c for c in conflicts if c.status == "unresolved"]
    assert len(unresolved) == 2


def test_semantic_contradiction_with_fake_nli():
    class _FakeEmbedder:
        async def embed(self, texts, deadline):
            return [[1.0, 0.0] for _ in texts]

    class _FakeNLI:
        async def predict(self, pairs, deadline):
            return [{"entailment": 0.05, "contradiction": 0.88, "neutral": 0.07} for _ in pairs]

    target = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("st-db1", "Use PostgreSQL as primary database."),
            _req("st-db2", "Use MongoDB as primary database."),
        ],
    )
    conflicts = asyncio.run(
        detect_conflicts(base=target, target=target, changes=[], embedder=_FakeEmbedder(), nli=_FakeNLI())
    )
    assert len(conflicts) == 1
    assert conflicts[0].conflict_type == "semantic_contradiction"
    assert conflicts[0].status == "needs_review"
