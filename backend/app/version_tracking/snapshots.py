"""Canonical project ledger snapshot construction, validation, and fingerprinting."""

from __future__ import annotations

import json
from typing import Any

from app.analysis.project_ledger import ProjectRequirementRecord
from app.project_versions import SnapshotValidationError, _json_bytes
from app.version_tracking.contracts import (
    CANONICAL_SCHEMA_VERSION,
    CANONICAL_SNAPSHOT_FORMAT,
    MAX_CANONICAL_SNAPSHOT_BYTES,
    CanonicalLedgerSnapshot,
    CanonicalRequirementSnapshot,
    CanonicalSourceReference,
    CanonicalVerificationSummary,
)

MAX_SOURCE_REFERENCES_PER_REQ = 5


def _compact_source_references(history: list[dict[str, Any]]) -> list[CanonicalSourceReference]:
    """Keep a bounded, non-quadratic provenance trail of recent/distinct ledger events."""
    refs: list[CanonicalSourceReference] = []
    seen: set[tuple[str | None, str | None, str]] = set()
    for event in history[-MAX_SOURCE_REFERENCES_PER_REQ:]:
        if not isinstance(event, dict):
            continue
        key = (
            event.get("analysis_id"),
            event.get("requirement_id"),
            str(event.get("change") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        refs.append(
            CanonicalSourceReference(
                analysis_id=key[0],
                requirement_id=key[1],
                change=key[2],
            )
        )
    return refs


def build_canonical_snapshot(
    *,
    project_id: str,
    project_type: str,
    ledger_snapshot: list[dict[str, Any]] | None,
) -> CanonicalLedgerSnapshot:
    """Build and validate a deterministic canonical snapshot from Project.requirement_ledger."""
    records = [ProjectRequirementRecord.model_validate(item) for item in (ledger_snapshot or [])]
    items: list[CanonicalRequirementSnapshot] = []
    for rec in sorted(records, key=lambda r: r.stable_id):
        ver = None
        if isinstance(rec.requirement.verification, dict) and rec.requirement.verification.get("state"):
            ver = CanonicalVerificationSummary(
                state=rec.requirement.verification["state"],
                method=rec.requirement.verification.get("method"),
            )
        items.append(
            CanonicalRequirementSnapshot(
                stable_id=rec.stable_id,
                statement=rec.requirement.statement,
                category=rec.requirement.category,
                status=rec.requirement.status,
                lifecycle=rec.lifecycle,
                modality=rec.requirement.modality,
                polarity=rec.requirement.polarity,
                verification=ver,
                evidence=list(rec.requirement.evidence),
                conflicts_with=sorted(dict.fromkeys(rec.conflicts_with)),
                superseded_by=rec.superseded_by,
                source_references=_compact_source_references(rec.history),
                review_reason=rec.review_reason,
            )
        )
    snapshot = CanonicalLedgerSnapshot(
        project_id=project_id,
        project_type=project_type or "unknown",
        requirements=items,
    )
    serialized = _json_bytes(snapshot.model_dump(mode="json"))
    if len(serialized) > MAX_CANONICAL_SNAPSHOT_BYTES:
        raise SnapshotValidationError(
            f"Canonical snapshot exceeds {MAX_CANONICAL_SNAPSHOT_BYTES} serialized bytes; cannot silently truncate requirements."
        )
    return snapshot


def validate_canonical_snapshot(
    snapshot_json: dict[str, Any],
    *,
    expected_project_id: str | None = None,
) -> CanonicalLedgerSnapshot:
    snapshot = CanonicalLedgerSnapshot.model_validate(snapshot_json)
    if expected_project_id is not None and snapshot.project_id != expected_project_id:
        raise SnapshotValidationError("Canonical snapshot project_id does not match project")
    return snapshot


def is_canonical_snapshot(version: Any) -> bool:
    """Return True only for server-captured canonical project ledger snapshots."""
    return (
        getattr(version, "snapshot_format", None) == CANONICAL_SNAPSHOT_FORMAT
        and getattr(version, "schema_version", None) == CANONICAL_SCHEMA_VERSION
        and isinstance(getattr(version, "source_metadata", None), dict)
        and version.source_metadata.get("capture_authority") == "server"
    )


from hashlib import sha256
from typing import Literal
from sqlalchemy.orm import Session
from app.project_versions import ProjectVersionService, SnapshotCreateRequest

CaptureTrigger = Literal[
    "initial_analysis",
    "subsequent_analysis",
    "requirement_review",
    "clarification_application",
    "canonical_checkpoint",
]

_DEFAULT_TRIGGER_TITLES: dict[str, str] = {
    "initial_analysis": "Initial project analysis",
    "subsequent_analysis": "Project analysis update",
    "requirement_review": "Requirement review resolution",
    "clarification_application": "Client clarification update",
    "canonical_checkpoint": "Canonical project checkpoint",
}


def auto_idempotency_key(trigger: CaptureTrigger, operation_id: str) -> str:
    raw = f"auto:{trigger}:{operation_id}"
    if len(raw) <= 128:
        return raw
    return f"auto:{trigger}:{sha256(operation_id.encode('utf-8')).hexdigest()[:32]}"


def capture_project_version(
    db: Session,
    *,
    project: Any,
    user_id: str,
    trigger: CaptureTrigger,
    operation_id: str,
    source_metadata: dict[str, Any] | None = None,
    title: str | None = None,
    description: str = "",
    ledger_snapshot: list[dict[str, Any]] | None = None,
) -> Any:
    """Capture an immutable canonical snapshot inside the caller's active transaction.

    Caller must hold the appropriate Project row lock and owns commit/rollback.
    """
    snapshot = build_canonical_snapshot(
        project_id=project.id,
        project_type=project.project_type,
        ledger_snapshot=ledger_snapshot if ledger_snapshot is not None else project.requirement_ledger,
    )
    meta = {
        **(source_metadata or {}),
        "capture_authority": "server",
        "trigger": trigger,
        "operation_id": operation_id,
    }
    payload = SnapshotCreateRequest(
        title=(title or _DEFAULT_TRIGGER_TITLES.get(trigger, "Project snapshot"))[:200],
        description=description[:5000],
        snapshot_format=CANONICAL_SNAPSHOT_FORMAT,
        schema_version=CANONICAL_SCHEMA_VERSION,
        snapshot=snapshot.model_dump(mode="json"),
        source_metadata=meta,
        idempotency_key=auto_idempotency_key(trigger, operation_id),
    )
    return ProjectVersionService.create_in_transaction(
        db,
        user_id=user_id,
        project_id=project.id,
        payload=payload,
        lock_project=False,
    )


def semantic_state_fingerprint(snapshot: CanonicalLedgerSnapshot) -> str:
    """Compute a deterministic fingerprint of semantically meaningful canonical state.

    Excludes input ordering, repeated analysis_id/source_references, and volatile
    metadata, while preserving negations, numbers, modality, lifecycle,
    verification state, conflicts, and supersession relationships.
    """
    meaningful = [
        {
            "stable_id": req.stable_id,
            "statement": req.statement.strip(),
            "category": req.category.value,
            "status": req.status.value,
            "lifecycle": req.lifecycle,
            "modality": req.modality,
            "polarity": req.polarity,
            "verification_state": req.verification.state if req.verification else None,
            "conflicts_with": sorted(req.conflicts_with),
            "superseded_by": req.superseded_by,
            "review_reason": req.review_reason.strip(),
        }
        for req in sorted(snapshot.requirements, key=lambda r: r.stable_id)
    ]
    payload = {
        "project_id": snapshot.project_id,
        "project_type": snapshot.project_type,
        "requirements": meaningful,
    }
    return sha256(_json_bytes(payload)).hexdigest()


def latest_canonical_version(db: Session, project_id: str) -> Any | None:
    from sqlalchemy import select
    from app.models import ProjectVersion

    versions = db.scalars(
        select(ProjectVersion)
        .where(ProjectVersion.project_id == project_id)
        .order_by(ProjectVersion.version_number.desc())
    ).all()
    for version in versions:
        if is_canonical_snapshot(version):
            return version
    return None


def capture_if_meaningful_change(
    db: Session,
    *,
    project: Any,
    user_id: str,
    trigger: CaptureTrigger,
    operation_id: str,
    source_metadata: dict[str, Any] | None = None,
    pre_mutation_ledger: list[dict[str, Any]] | None = None,
) -> Any | None:
    """Capture a canonical snapshot only when project state meaningfully changed.

    Also captures a real pre-mutation baseline if an existing populated project
    has no prior canonical snapshot.
    """
    latest = latest_canonical_version(db, project.id)
    if latest is None and pre_mutation_ledger:
        pre_snap = build_canonical_snapshot(
            project_id=project.id,
            project_type=project.project_type,
            ledger_snapshot=pre_mutation_ledger,
        )
        if pre_snap.requirements:
            pre_fp = semantic_state_fingerprint(pre_snap)
            latest = capture_project_version(
                db,
                project=project,
                user_id=user_id,
                trigger="canonical_checkpoint",
                operation_id=f"{operation_id}:baseline",
                title="Initial baseline (captured from existing ledger)",
                description="Baseline captured before subsequent project ledger change.",
                source_metadata={"baseline": True, "semantic_fingerprint": pre_fp},
                ledger_snapshot=pre_mutation_ledger,
            )

    current_ledger = project.requirement_ledger or []
    if not current_ledger and latest is None:
        return None

    candidate = build_canonical_snapshot(
        project_id=project.id,
        project_type=project.project_type,
        ledger_snapshot=current_ledger,
    )
    if not candidate.requirements and latest is None:
        return None

    candidate_fp = semantic_state_fingerprint(candidate)
    if latest is not None:
        prev_snap = validate_canonical_snapshot(latest.snapshot_json, expected_project_id=project.id)
        if semantic_state_fingerprint(prev_snap) == candidate_fp:
            return None

    meta = {**(source_metadata or {}), "semantic_fingerprint": candidate_fp}
    return capture_project_version(
        db,
        project=project,
        user_id=user_id,
        trigger=trigger,
        operation_id=operation_id,
        source_metadata=meta,
        ledger_snapshot=current_ledger,
    )
