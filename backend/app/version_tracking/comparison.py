"""Directional canonical project version comparison and change classification."""

from __future__ import annotations

import re
from typing import Any

from app.version_tracking.conflicts import detect_conflicts
from app.version_tracking.contracts import (
    CANONICAL_SCHEMA_VERSION,
    CANONICAL_SNAPSHOT_FORMAT,
    CanonicalLedgerSnapshot,
    CanonicalRequirementSnapshot,
    ChangeCategory,
    ComparisonSummaryCounts,
    FieldDiff,
    RequirementChange,
    VersionComparisonResult,
    VersionReference,
    unsupported_comparison_result,
)
from app.version_tracking.matching import MatchedPair, match_requirements

_UNITS_RE = re.compile(r"\b(INR|USD|EUR|GBP|CAD|AUD|pages|users|seats|days|weeks|months|years)\b", re.IGNORECASE)
_NUMBERS_RE = re.compile(r"(?<![\w])\d+(?:[,.]\d+)*")


def _extract_units(text: str) -> tuple[str, ...]:
    return tuple(sorted({m.upper() for m in _UNITS_RE.findall(text)}))


def _extract_numbers(text: str) -> tuple[str, ...]:
    return tuple(_NUMBERS_RE.findall(text))


def _compute_field_diffs(
    b: CanonicalRequirementSnapshot,
    t: CanonicalRequirementSnapshot,
) -> list[FieldDiff]:
    diffs: list[FieldDiff] = []
    if b.statement.strip() != t.statement.strip():
        diffs.append(FieldDiff(field="statement", before=b.statement, after=t.statement))
    if b.category != t.category:
        diffs.append(FieldDiff(field="category", before=b.category.value, after=t.category.value))
    if b.status != t.status:
        diffs.append(FieldDiff(field="status", before=b.status.value, after=t.status.value))
    if b.lifecycle != t.lifecycle:
        diffs.append(FieldDiff(field="lifecycle", before=b.lifecycle, after=t.lifecycle))
    if b.modality != t.modality:
        diffs.append(FieldDiff(field="modality", before=b.modality, after=t.modality))
    if b.polarity != t.polarity:
        diffs.append(FieldDiff(field="polarity", before=b.polarity, after=t.polarity))
    b_ver = b.verification.state if b.verification else None
    t_ver = t.verification.state if t.verification else None
    if b_ver != t_ver:
        diffs.append(FieldDiff(field="verification.state", before=b_ver, after=t_ver))
    if b.superseded_by != t.superseded_by:
        diffs.append(FieldDiff(field="superseded_by", before=b.superseded_by, after=t.superseded_by))
    if sorted(b.conflicts_with) != sorted(t.conflicts_with):
        diffs.append(FieldDiff(field="conflicts_with", before=sorted(b.conflicts_with), after=sorted(t.conflicts_with)))
    return diffs


def _classify_matched_pair(pair: MatchedPair, index: int) -> RequirementChange:
    b, t = pair.base, pair.target
    diffs = _compute_field_diffs(b, t)
    diff_fields = {d.field for d in diffs}
    flags: list[ChangeCategory] = []
    warnings = list(pair.warnings)

    if pair.match_method == "explicit_supersession" or (b.lifecycle != "superseded" and t.lifecycle == "superseded"):
        flags.append("superseded")
    if "status" in diff_fields:
        flags.append("status_changed")
    if "verification.state" in diff_fields:
        flags.append("verification_changed")
    if "lifecycle" in diff_fields:
        flags.append("lifecycle_changed")

    t_verified = bool(t.verification and t.verification.state == "supported")
    is_clarified = (
        b.status.value in {"missing", "unclear"}
        and t.status.value == "confirmed"
        and t_verified
    )

    if pair.match_method == "semantic_equivalence" and diff_fields <= {"statement"}:
        primary: ChangeCategory = "common"
        explanation = "Requirement wording paraphrased with equivalent meaning."
        flags = ["common"]
    elif "superseded" in flags:
        primary = "superseded"
        explanation = f"Requirement '{b.statement}' was superseded by '{t.statement}'."
    elif is_clarified:
        primary = "clarified"
        if "clarified" not in flags:
            flags.insert(0, "clarified")
        explanation = f"Unresolved requirement clarified from '{b.statement}' to '{t.statement}'."
    elif b.status.value in {"missing", "unclear"} and t.status.value == "confirmed" and not t_verified:
        primary = "potential_change"
        flags.append("potential_change")
        warnings.append("Status transitioned to confirmed without verified support.")
        explanation = f"Requirement '{t.statement}' transitioned to confirmed without verification support."
    elif b.lifecycle != "rejected" and t.lifecycle == "rejected":
        primary = "removed"
        flags.insert(0, "removed")
        explanation = f"Requirement '{b.statement}' was rejected."
    elif diff_fields & {"statement", "modality", "polarity", "category"}:
        primary = "modified"
        flags.insert(0, "modified")
        b_units, t_units = _extract_units(b.statement), _extract_units(t.statement)
        b_nums, t_nums = _extract_numbers(b.statement), _extract_numbers(t.statement)
        if b_units and t_units and b_units != t_units:
            explanation = f"Requirement modified with changed units/currency ({', '.join(b_units)} -> {', '.join(t_units)})."
        elif b_nums != t_nums:
            explanation = f"Requirement modified: '{b.statement}' -> '{t.statement}'."
        elif b.modality != t.modality or b.polarity != t.polarity:
            explanation = f"Requirement scope/modality changed ({b.modality}/{b.polarity} -> {t.modality}/{t.polarity})."
        else:
            explanation = f"Requirement modified: '{b.statement}' -> '{t.statement}'."
    elif "status_changed" in flags:
        primary = "status_changed"
        explanation = f"Requirement status changed from {b.status.value} to {t.status.value}."
    elif "verification_changed" in flags:
        primary = "verification_changed"
        b_v = b.verification.state if b.verification else "none"
        t_v = t.verification.state if t.verification else "none"
        explanation = f"Verification state changed from {b_v} to {t_v}."
    elif "lifecycle_changed" in flags:
        primary = "lifecycle_changed"
        explanation = f"Lifecycle changed from {b.lifecycle} to {t.lifecycle}."
    else:
        primary = "common"
        flags = ["common"]
        explanation = "Requirement unchanged."

    return RequirementChange(
        change_id=f"ch-{index}",
        primary_change=primary,
        change_flags=list(dict.fromkeys(flags)),
        match_method=pair.match_method,
        base_requirement=b,
        target_requirement=t,
        field_diffs=diffs,
        explanation=explanation,
        diagnostic_scores=pair.diagnostic_scores,
        warnings=list(dict.fromkeys(warnings)),
    )


async def compare_canonical_snapshots(
    *,
    project_id: str,
    base_version: VersionReference,
    target_version: VersionReference,
    base_snapshot: CanonicalLedgerSnapshot,
    target_snapshot: CanonicalLedgerSnapshot,
    embedder: Any = None,
    nli: Any = None,
    deadline: float = 4.0,
) -> VersionComparisonResult:
    """Compare two validated canonical snapshots directionally (base -> target)."""
    if (
        base_version.snapshot_format != CANONICAL_SNAPSHOT_FORMAT
        or target_version.snapshot_format != CANONICAL_SNAPSHOT_FORMAT
        or base_version.schema_version != CANONICAL_SCHEMA_VERSION
        or target_version.schema_version != CANONICAL_SCHEMA_VERSION
    ):
        return unsupported_comparison_result(
            project_id=project_id,
            base_version=base_version,
            target_version=target_version,
            reason="Comparison requires server-captured canonical project_requirement_ledger snapshots.",
        )

    outcome = await match_requirements(
        base_snapshot,
        target_snapshot,
        embedder=embedder,
        nli=nli,
        deadline=deadline,
    )

    changes: list[RequirementChange] = []
    idx = 1
    for pair in outcome.matched:
        changes.append(_classify_matched_pair(pair, idx))
        idx += 1

    for amb in outcome.ambiguous_pairs:
        changes.append(
            RequirementChange(
                change_id=f"ch-{idx}",
                primary_change="potential_change",
                change_flags=["potential_change", "uncertain"],
                match_method="unresolved",
                base_requirement=amb.base,
                target_requirement=amb.target,
                field_diffs=_compute_field_diffs(amb.base, amb.target),
                explanation=f"Ambiguous relationship between '{amb.base.statement}' and '{amb.target.statement}'.",
                diagnostic_scores=amb.diagnostic_scores,
                warnings=amb.warnings,
            )
        )
        idx += 1

    for b_req in outcome.unmatched_base:
        if b_req.lifecycle == "superseded":
            cat: ChangeCategory = "superseded"
            exp = f"Requirement '{b_req.statement}' was superseded."
        elif b_req.lifecycle == "rejected":
            cat = "removed"
            exp = f"Proposal '{b_req.statement}' was rejected."
        elif outcome.semantic_available:
            cat = "removed"
            exp = f"Requirement '{b_req.statement}' is no longer present in target snapshot."
        else:
            cat = "uncertain"
            exp = f"Requirement '{b_req.statement}' is absent from target snapshot (semantic matching unavailable)."
        changes.append(
            RequirementChange(
                change_id=f"ch-{idx}",
                primary_change=cat,
                change_flags=[cat],
                match_method="unresolved",
                base_requirement=b_req,
                target_requirement=None,
                explanation=exp,
            )
        )
        idx += 1

    for t_req in outcome.unmatched_target:
        if t_req.lifecycle == "review":
            exp = f"New requirement '{t_req.statement}' added and awaiting review."
        else:
            exp = f"New requirement '{t_req.statement}' added to scope."
        changes.append(
            RequirementChange(
                change_id=f"ch-{idx}",
                primary_change="added",
                change_flags=["added"],
                match_method="unresolved",
                base_requirement=None,
                target_requirement=t_req,
                explanation=exp,
            )
        )
        idx += 1

    conflicts = await detect_conflicts(
        base=base_snapshot,
        target=target_snapshot,
        changes=changes,
        embedder=embedder,
        nli=nli,
        deadline=deadline,
    )
    status = "complete" if outcome.semantic_available or (not outcome.unmatched_base and not outcome.unmatched_target) else "limited"
    summary = ComparisonSummaryCounts.from_changes(changes, conflicts)
    return VersionComparisonResult(
        project_id=project_id,
        base_version=base_version,
        target_version=target_version,
        comparison_status=status,
        semantic_available=outcome.semantic_available,
        changes=changes,
        conflicts=conflicts,
        summary=summary,
        warnings=list(dict.fromkeys(outcome.warnings)),
    )
