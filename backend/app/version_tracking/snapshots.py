"""Compact, validated immutable project requirement snapshots."""

from __future__ import annotations

from hashlib import sha256
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.analysis.project_ledger import ProjectRequirementRecord
from app.analysis.ledger import ClaimVerification
from app.project_versions import SnapshotValidationError, _json_bytes
from app.schemas import RequirementCategory, RequirementStatus, SourceEvidence

CANONICAL_FORMAT = "project_requirement_ledger"
CANONICAL_SCHEMA_VERSION = 1
MAX_CANONICAL_BYTES = 2 * 1024 * 1024


class SnapshotRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stable_id: str = Field(min_length=1, max_length=128)
    statement: str = Field(min_length=1)
    category: RequirementCategory
    status: RequirementStatus
    lifecycle: Literal["active", "review", "superseded", "rejected"]
    modality: Literal["required", "preferred", "optional", "conditional", "prohibited", "undecided"] | None
    polarity: Literal["positive", "negative"] | None
    verification: dict[str, Any] | None
    evidence: list[SourceEvidence]
    source_references: list[str]
    conflicts_with: list[str]
    superseded_by: str | None
    review_reason: str
    last_event: dict[str, Any] | None

    @field_validator("stable_id")
    @classmethod
    def valid_stable_id(cls, value: str) -> str:
        if value != value.strip() or any(ch.isspace() for ch in value):
            raise ValueError("stable ID must not contain whitespace")
        return value

    @field_validator("verification")
    @classmethod
    def valid_verification(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return ClaimVerification.model_validate(value).model_dump(mode="json") if value is not None else None


class CanonicalSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1)
    project_type: Literal["software", "hardware", "other", "unknown"]
    requirements: list[SnapshotRequirement]

    @model_validator(mode="after")
    def validate_relationships(self) -> "CanonicalSnapshot":
        ids = [item.stable_id for item in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate stable requirement IDs")
        known = set(ids)
        for item in self.requirements:
            if (item.stable_id in item.conflicts_with or not set(item.conflicts_with) <= known or
                    len(item.conflicts_with) != len(set(item.conflicts_with))):
                raise ValueError("invalid conflict relationship")
            if item.superseded_by is not None and (item.superseded_by not in known or item.superseded_by == item.stable_id):
                raise ValueError("invalid supersession relationship")
        if len(_json_bytes(self.model_dump(mode="json"))) > MAX_CANONICAL_BYTES:
            raise ValueError(f"canonical snapshot exceeds {MAX_CANONICAL_BYTES} serialized bytes")
        return self


def build_snapshot(project_id: str, project_type: str, ledger: list[dict]) -> CanonicalSnapshot:
    records = [ProjectRequirementRecord.model_validate(item) for item in ledger]
    requirements = []
    for record in sorted(records, key=lambda item: item.stable_id):
        req = record.requirement
        event = next((item for item in reversed(record.history) if item.get("change") != "unchanged"),
                     record.history[-1] if record.history else None)
        requirements.append(SnapshotRequirement(
            stable_id=record.stable_id, statement=req.statement, category=req.category,
            status=req.status, lifecycle=record.lifecycle, modality=req.modality,
            polarity=req.polarity, verification=req.verification,
            evidence=req.evidence, source_references=sorted(set(req.evidence_ids)),
            conflicts_with=sorted(set(record.conflicts_with)), superseded_by=record.superseded_by,
            review_reason=record.review_reason,
            last_event=event,
        ))
    return CanonicalSnapshot(project_id=project_id, project_type=project_type, requirements=requirements)


def validate_stored_snapshot(snapshot: dict, project_id: str, snapshot_format: str, schema_version: int) -> CanonicalSnapshot:
    if snapshot_format != CANONICAL_FORMAT or schema_version != CANONICAL_SCHEMA_VERSION:
        raise SnapshotValidationError("unsupported canonical snapshot format or schema version")
    result = CanonicalSnapshot.model_validate(snapshot)
    if result.project_id != project_id:
        raise SnapshotValidationError("snapshot project association does not match")
    return result


def snapshot_digest(snapshot: CanonicalSnapshot) -> str:
    return sha256(_json_bytes({"snapshot_format": CANONICAL_FORMAT, "schema_version": CANONICAL_SCHEMA_VERSION,
                               "snapshot": snapshot.model_dump(mode="json")})).hexdigest()


def semantic_fingerprint(snapshot: CanonicalSnapshot) -> str:
    """Hash tracked scope, excluding extraction noise and repeated provenance."""
    state = [{
        "stable_id": item.stable_id,
        "statement": " ".join(item.statement.split()),
        "category": item.category.value,
        "status": item.status.value,
        "lifecycle": item.lifecycle,
        "modality": item.modality,
        "polarity": item.polarity,
        "verification_state": (item.verification or {}).get("state"),
        "conflicts_with": sorted(item.conflicts_with),
        "superseded_by": item.superseded_by,
        "review_reason": item.review_reason.strip(),
    } for item in sorted(snapshot.requirements, key=lambda item: item.stable_id)]
    return sha256(_json_bytes({"project_type": snapshot.project_type, "requirements": state})).hexdigest()
