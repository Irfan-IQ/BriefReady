from app.version_tracking.contracts import (
    CANONICAL_SCHEMA_VERSION,
    CANONICAL_SNAPSHOT_FORMAT,
    ComparisonSummaryCounts,
    DiagnosticScores,
    FieldDiff,
    RequirementChange,
    VersionComparisonResult,
    VersionReference,
    unsupported_comparison_result,
)


def _vref(vid: str, num: int, fmt: str = CANONICAL_SNAPSHOT_FORMAT) -> VersionReference:
    return VersionReference(
        version_id=vid,
        version_number=num,
        title=f"v{num}",
        snapshot_format=fmt,
        schema_version=CANONICAL_SCHEMA_VERSION,
        content_digest="d" * 64,
    )


def test_comparison_contracts_summary_and_unsupported_format():
    ch1 = RequirementChange(
        change_id="c1",
        primary_change="modified",
        change_flags=["modified", "status_changed"],
        match_method="stable_id",
        field_diffs=[FieldDiff(field="statement", before="50000", after="40000")],
        explanation="Budget updated.",
        diagnostic_scores=DiagnosticScores(embedding_similarity=0.91),
    )
    ch2 = RequirementChange(
        change_id="c2",
        primary_change="added",
        change_flags=["added"],
        match_method="unresolved",
        explanation="New dashboard.",
    )
    summary = ComparisonSummaryCounts.from_changes([ch1, ch2], [])
    assert summary.modified == 1
    assert summary.added == 1
    assert summary.status_changed == 0  # exclusive primary count
    assert summary.total_changes == 2

    res = VersionComparisonResult(
        project_id="p1",
        base_version=_vref("v1", 1),
        target_version=_vref("v2", 2),
        comparison_status="complete",
        changes=[ch1, ch2],
        summary=summary,
    )
    assert res.summary.total_changes == len(res.changes)

    unsupported = unsupported_comparison_result(
        project_id="p1",
        base_version=_vref("v1", 1, fmt="manual_snapshot"),
        target_version=_vref("v2", 2),
        reason="Manual snapshots cannot be semantically compared.",
    )
    assert unsupported.comparison_status == "unsupported_format"
    assert unsupported.summary.total_changes == 0
