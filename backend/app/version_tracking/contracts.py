"""Validated contracts for canonical project ledger snapshots, comparisons, conflicts, and graphs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas import RequirementCategory, RequirementStatus, SourceEvidence

CANONICAL_SNAPSHOT_FORMAT = "project_requirement_ledger"
CANONICAL_SCHEMA_VERSION = 1
RESERVED_SNAPSHOT_FORMATS = frozenset({CANONICAL_SNAPSHOT_FORMAT})
MAX_CANONICAL_SNAPSHOT_BYTES = 1024 * 1024  # 1 MiB compact canonical snapshot bound


class CanonicalVerificationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["pending", "supported", "contradicted", "unsupported", "uncertain", "not_applicable"]
    method: str | None = None


class CanonicalSourceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis_id: str | None = None
    requirement_id: str | None = None
    change: str = ""


class CanonicalRequirementSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stable_id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    category: RequirementCategory
    status: RequirementStatus
    lifecycle: Literal["active", "review", "superseded", "rejected"]
    modality: Literal["required", "preferred", "optional", "conditional", "prohibited", "undecided"] | None = None
    polarity: Literal["positive", "negative"] | None = None
    verification: CanonicalVerificationSummary | None = None
    evidence: list[SourceEvidence] = Field(default_factory=list)
    conflicts_with: list[str] = Field(default_factory=list)
    superseded_by: str | None = None
    source_references: list[CanonicalSourceReference] = Field(default_factory=list)
    review_reason: str = ""


class CanonicalLedgerSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1)
    project_type: str = "unknown"
    requirements: list[CanonicalRequirementSnapshot] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_graph_integrity(self) -> "CanonicalLedgerSnapshot":
        ids = [req.stable_id for req in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError("Canonical snapshot contains duplicate stable_id values")
        id_set = set(ids)
        for req in self.requirements:
            if req.superseded_by is not None:
                if req.superseded_by == req.stable_id:
                    raise ValueError(f"Requirement {req.stable_id} cannot supersede itself")
                if req.superseded_by not in id_set:
                    raise ValueError(f"Requirement {req.stable_id} references unknown superseded_by {req.superseded_by}")
            for conflict_id in req.conflicts_with:
                if conflict_id == req.stable_id:
                    raise ValueError(f"Requirement {req.stable_id} cannot conflict with itself")
                if conflict_id not in id_set:
                    raise ValueError(f"Requirement {req.stable_id} references unknown conflict {conflict_id}")
        return self
