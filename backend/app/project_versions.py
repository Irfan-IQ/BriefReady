"""Pipeline-independent project snapshot contracts and persistence service."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Project, ProjectVersion, User, new_id, utc_now

MAX_SNAPSHOT_BYTES = 512 * 1024
MAX_SOURCE_METADATA_BYTES = 32 * 1024
MAX_NESTING_DEPTH = 20
RESERVED_SNAPSHOT_FORMATS = frozenset({"project_requirement_ledger"})
RESERVED_IDEMPOTENCY_PREFIX = "server:"


class SnapshotValidationError(ValueError):
    pass


def _check_json(value: Any, depth: int = 0) -> None:
    if depth > MAX_NESTING_DEPTH:
        raise SnapshotValidationError("snapshot nesting is too deep")
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SnapshotValidationError("snapshot numbers must be finite")
        return
    if isinstance(value, list):
        for item in value:
            _check_json(item, depth + 1)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise SnapshotValidationError("snapshot object keys must be strings")
            _check_json(item, depth + 1)
        return
    raise SnapshotValidationError("snapshot contains a non-JSON value")


def _json_bytes(value: Any) -> bytes:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise SnapshotValidationError("snapshot contains invalid JSON") from exc


class SnapshotCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    snapshot_format: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z][A-Za-z0-9_.-]*$")
    schema_version: int = Field(gt=0, le=10000)
    snapshot: dict[str, Any]
    source_metadata: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_json(self) -> "SnapshotCreateRequest":
        if self.snapshot_format in RESERVED_SNAPSHOT_FORMATS:
            raise ValueError("snapshot_format is reserved for server-generated canonical snapshots")
        if self.idempotency_key and self.idempotency_key.startswith(RESERVED_IDEMPOTENCY_PREFIX):
            raise ValueError("idempotency_key uses a reserved server prefix")
        _check_json(self.snapshot)
        if len(_json_bytes(self.snapshot)) > MAX_SNAPSHOT_BYTES:
            raise ValueError(f"snapshot exceeds {MAX_SNAPSHOT_BYTES} serialized bytes")
        if self.source_metadata is not None:
            _check_json(self.source_metadata)
            if len(_json_bytes(self.source_metadata)) > MAX_SOURCE_METADATA_BYTES:
                raise ValueError(f"source_metadata exceeds {MAX_SOURCE_METADATA_BYTES} serialized bytes")
        return self


class ProjectVersionMetadata(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    created_by_user_id: str
    version_number: int
    title: str
    description: str
    snapshot_format: str
    schema_version: int
    content_digest: str
    created_at: Any


class ProjectVersionDetail(ProjectVersionMetadata):
    snapshot: dict[str, Any]
    source_metadata: dict[str, Any] | None = None


class ProjectVersionHistory(BaseModel):
    items: list[ProjectVersionMetadata]
    next_before_version: int | None = None


class ProjectVersionConflict(ValueError):
    pass


class ProjectVersionService:
    @staticmethod
    def _digest(payload: SnapshotCreateRequest, *, include_metadata: bool) -> str:
        data: dict[str, Any] = {
            "snapshot_format": payload.snapshot_format,
            "schema_version": payload.schema_version,
            "snapshot": payload.snapshot,
        }
        if include_metadata:
            data.update({"title": payload.title, "description": payload.description, "source_metadata": payload.source_metadata})
        return sha256(_json_bytes(data)).hexdigest()

    @classmethod
    def create_in_transaction(
        cls,
        db: Session,
        *,
        user_id: str,
        project_id: str,
        payload: SnapshotCreateRequest,
        lock_project: bool = False,
    ) -> ProjectVersion:
        """Persist a ProjectVersion inside the caller's transaction without committing."""
        if lock_project:
            project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
            if project is None or project.user_id != user_id:
                raise LookupError("Project not found")
        creation_digest = cls._digest(payload, include_metadata=True)
        if payload.idempotency_key:
            existing = db.scalar(
                select(ProjectVersion).where(
                    ProjectVersion.project_id == project_id,
                    ProjectVersion.idempotency_key == payload.idempotency_key,
                )
            )
            if existing:
                if existing.idempotency_digest == creation_digest:
                    return existing
                raise ProjectVersionConflict("idempotency key was already used with different content")
        latest = db.scalar(select(func.max(ProjectVersion.version_number)).where(ProjectVersion.project_id == project_id)) or 0
        version = ProjectVersion(
            id=new_id(), project_id=project_id, created_by_user_id=user_id, version_number=latest + 1,
            title=payload.title, description=payload.description, snapshot_format=payload.snapshot_format,
            schema_version=payload.schema_version, snapshot_json=deepcopy(payload.snapshot),
            content_digest=cls._digest(payload, include_metadata=False), source_metadata=deepcopy(payload.source_metadata),
            idempotency_key=payload.idempotency_key, idempotency_digest=creation_digest if payload.idempotency_key else None,
            created_at=utc_now(),
        )
        db.add(version)
        db.flush()
        return version

    @classmethod
    def create(cls, db: Session, user: User, project_id: str, payload: SnapshotCreateRequest) -> ProjectVersion:
        version = cls.create_in_transaction(
            db, user_id=user.id, project_id=project_id, payload=payload, lock_project=True
        )
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ProjectVersionConflict("project version could not be created due to a concurrent conflict") from exc
        db.refresh(version)
        return version


def create_project_version(db: Session, user: User, project_id: str, payload: SnapshotCreateRequest) -> ProjectVersion:
    """Persist one explicit snapshot using the service's single transaction protocol."""
    return ProjectVersionService.create(db, user, project_id, payload)


def to_detail(version: ProjectVersion) -> ProjectVersionDetail:
    return ProjectVersionDetail.model_validate({**version.__dict__, "snapshot": deepcopy(version.snapshot_json)})
