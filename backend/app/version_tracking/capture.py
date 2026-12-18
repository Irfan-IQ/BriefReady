"""Capture a canonical version inside a caller-owned database transaction."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Project, ProjectVersion, new_id, utc_now
from app.project_versions import ProjectVersionConflict, SnapshotValidationError, _json_bytes
from app.version_tracking.snapshots import (CANONICAL_FORMAT, CANONICAL_SCHEMA_VERSION,
                                            build_snapshot, semantic_fingerprint, snapshot_digest,
                                            validate_stored_snapshot)

TRIGGERS = frozenset({"initial_analysis", "project_analysis", "owner_review", "clarification_application", "checkpoint", "baseline"})


def trusted_canonical_version(version: ProjectVersion) -> bool:
    metadata = version.source_metadata or {}
    trigger, operation_id = metadata.get("trigger"), metadata.get("operation_id")
    if trigger not in TRIGGERS or not isinstance(operation_id, str) or not operation_id:
        return False
    expected_key = "server:" + sha256(_json_bytes([version.project_id, trigger, operation_id])).hexdigest()
    return (version.snapshot_format == CANONICAL_FORMAT and
            version.schema_version == CANONICAL_SCHEMA_VERSION and
            version.idempotency_key == expected_key and
            version.idempotency_digest == version.content_digest)


def capture_project_version(db: Session, project: Project, user_id: str, *, trigger: str,
                            operation_id: str, ledger: list[dict] | None = None,
                            source_metadata: dict | None = None) -> ProjectVersion:
    """Flush one snapshot but leave commit/rollback to the caller.

    The project row is locked here so manual and automatic number allocation share
    the same serialisation point on PostgreSQL. A retry with the same operation
    identity returns its existing version only when the snapshot is unchanged.
    """
    if trigger not in TRIGGERS or not operation_id or not operation_id.strip():
        raise SnapshotValidationError("valid trigger and operation identity are required")
    locked = db.scalar(select(Project).where(Project.id == project.id).with_for_update())
    if locked is None or locked.user_id != user_id:
        raise LookupError("Project not found")
    snapshot = build_snapshot(locked.id, locked.project_type, ledger if ledger is not None else locked.requirement_ledger or [])
    body = snapshot.model_dump(mode="json")
    digest = snapshot_digest(snapshot)
    key = "server:" + sha256(_json_bytes([locked.id, trigger, operation_id])).hexdigest()
    existing = db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == locked.id,
                                                       ProjectVersion.idempotency_key == key))
    if existing is not None:
        if existing.content_digest == digest:
            return existing
        raise ProjectVersionConflict("operation identity was reused for a different canonical state")
    metadata = {**(source_metadata or {}), "trigger": trigger, "operation_id": operation_id}
    if len(_json_bytes(metadata)) > 32 * 1024:
        raise SnapshotValidationError("source metadata is too large")
    latest = db.scalar(select(func.max(ProjectVersion.version_number)).where(ProjectVersion.project_id == locked.id)) or 0
    version = ProjectVersion(
        id=new_id(), project_id=locked.id, created_by_user_id=user_id, version_number=latest + 1,
        title=f"Project scope: {trigger.replace('_', ' ')}", description="",
        snapshot_format=CANONICAL_FORMAT, schema_version=CANONICAL_SCHEMA_VERSION,
        snapshot_json=deepcopy(body), content_digest=digest, source_metadata=deepcopy(metadata),
        idempotency_key=key, idempotency_digest=digest, created_at=utc_now(),
    )
    db.add(version)
    try:
        db.flush()
    except IntegrityError as exc:
        raise ProjectVersionConflict("concurrent project version capture failed") from exc
    return version


def capture_if_meaningful(db: Session, project: Project, user_id: str, *, trigger: str,
                          operation_id: str, ledger: list[dict] | None = None,
                          source_metadata: dict | None = None) -> ProjectVersion | None:
    """Capture only when tracked project scope differs from latest canonical state."""
    locked = db.scalar(select(Project).where(Project.id == project.id).with_for_update())
    if locked is None or locked.user_id != user_id:
        raise LookupError("Project not found")
    current = build_snapshot(project.id, project.project_type, ledger if ledger is not None else project.requirement_ledger or [])
    if not current.requirements:
        return None
    latest = db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == project.id,
                                                    ProjectVersion.snapshot_format == CANONICAL_FORMAT,
                                                    ProjectVersion.schema_version == CANONICAL_SCHEMA_VERSION,
                                                    ProjectVersion.idempotency_key.like("server:%"))
                       .order_by(ProjectVersion.version_number.desc()))
    if latest is not None:
        if not trusted_canonical_version(latest):
            raise SnapshotValidationError("latest canonical version has invalid server provenance")
        previous = validate_stored_snapshot(latest.snapshot_json, project.id, latest.snapshot_format, latest.schema_version)
        if snapshot_digest(previous) != latest.content_digest:
            raise SnapshotValidationError("latest canonical snapshot digest does not match its content")
        if semantic_fingerprint(current) == semantic_fingerprint(previous):
            return None
    return capture_project_version(db, project, user_id, trigger=trigger, operation_id=operation_id,
                                   ledger=ledger, source_metadata=source_metadata)
