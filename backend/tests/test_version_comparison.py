import asyncio

from app.version_tracking.comparison import compare_canonical_snapshots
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
    status: str = "confirmed",
    lifecycle: str = "active",
    modality: str = "required",
    polarity: str = "positive",
    ver_state: str = "supported",
) -> CanonicalRequirementSnapshot:
    return CanonicalRequirementSnapshot(
        stable_id=sid,
        statement=stmt,
        category=category,
        status=status,
        lifecycle=lifecycle,
        modality=modality,
        polarity=polarity,
        verification=CanonicalVerificationSummary(state=ver_state, method="hybrid"),
    )


def test_change_classification_across_categories():
    base = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("st-auth", "User authentication is required."),
            _req("st-budget", "Maximum budget is INR 50,000.", category="constraint"),
            _req("st-pay", "Payment method is unclear.", status="missing", lifecycle="review", modality="undecided", ver_state="pending"),
            _req("st-opt", "Support dark mode.", modality="required"),
            _req("st-curr", "Budget is USD 1000.", category="constraint"),
            _req("st-rej", "Legacy XML export.", lifecycle="rejected"),
        ],
    )
    target = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("st-auth", "User authentication is required."),
            _req("st-budget", "Maximum budget is INR 40,000.", category="constraint"),
            _req("st-pay", "UPI payment is required.", status="confirmed", lifecycle="active", modality="required", ver_state="supported"),
            _req("st-opt", "Support dark mode.", modality="optional"),
            _req("st-curr", "Budget is EUR 1000.", category="constraint"),
            _req("st-admin", "Add admin dashboard."),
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
    by_sid = {
        (c.target_requirement.stable_id if c.target_requirement else c.base_requirement.stable_id): c
        for c in res.changes
    }
    assert by_sid["st-auth"].primary_change == "common"
    assert by_sid["st-budget"].primary_change == "modified"
    assert by_sid["st-pay"].primary_change == "clarified"
    assert by_sid["st-opt"].primary_change == "modified"
    assert "units/currency" in by_sid["st-curr"].explanation.casefold()
    assert by_sid["st-rej"].primary_change == "removed"
    assert by_sid["st-admin"].primary_change == "added"
    assert res.summary.total_changes == len(res.changes)
