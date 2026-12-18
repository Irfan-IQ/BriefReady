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


from typing import Any

MatchMethod = Literal[
    "stable_id",
    "explicit_supersession",
    "exact_content",
    "semantic_equivalence",
    "semantic_clarification",
    "unresolved",
]

ChangeCategory = Literal[
    "common",
    "added",
    "removed",
    "modified",
    "clarified",
    "status_changed",
    "verification_changed",
    "lifecycle_changed",
    "superseded",
    "potential_change",
    "uncertain",
]


class VersionReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version_id: str
    version_number: int
    title: str
    snapshot_format: str
    schema_version: int
    content_digest: str
    created_at: Any = None


class FieldDiff(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str
    before: Any = None
    after: Any = None


class DiagnosticScores(BaseModel):
    """Explicitly named raw model scores (not calibrated probabilities)."""
    model_config = ConfigDict(extra="forbid")
    embedding_similarity: float | None = None
    entailment_forward: float | None = None
    entailment_backward: float | None = None
    contradiction_max: float | None = None


class RequirementChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    change_id: str
    primary_change: ChangeCategory
    change_flags: list[ChangeCategory] = Field(default_factory=list)
    match_method: MatchMethod
    base_requirement: CanonicalRequirementSnapshot | None = None
    target_requirement: CanonicalRequirementSnapshot | None = None
    field_diffs: list[FieldDiff] = Field(default_factory=list)
    explanation: str = ""
    diagnostic_scores: DiagnosticScores | None = None
    warnings: list[str] = Field(default_factory=list)


class ConflictItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conflict_id: str
    requirement_ids: list[str] = Field(default_factory=list)
    base_requirement_id: str | None = None
    target_requirement_id: str | None = None
    conflict_type: Literal[
        "recorded_conflict",
        "deterministic_incompatibility",
        "semantic_contradiction",
        "resolved_conflict",
        "intentional_supersession",
        "uncertain_relationship",
    ]
    status: Literal["unresolved", "resolved", "superseded", "needs_review"]
    reason: str
    evidence: list[SourceEvidence] = Field(default_factory=list)
    resolution_reference: str | None = None
    review_recommended: bool = True
    diagnostic_scores: DiagnosticScores | None = None


class ComparisonSummaryCounts(BaseModel):
    """Exclusive counts based on each RequirementChange.primary_change."""
    model_config = ConfigDict(extra="forbid")
    common: int = 0
    added: int = 0
    removed: int = 0
    modified: int = 0
    clarified: int = 0
    status_changed: int = 0
    verification_changed: int = 0
    lifecycle_changed: int = 0
    superseded: int = 0
    potential_change: int = 0
    uncertain: int = 0
    unresolved_conflicts: int = 0
    total_changes: int = 0

    @classmethod
    def from_changes(
        cls,
        changes: list[RequirementChange],
        conflicts: list[ConflictItem],
    ) -> "ComparisonSummaryCounts":
        counts: dict[str, int] = {
            "common": 0,
            "added": 0,
            "removed": 0,
            "modified": 0,
            "clarified": 0,
            "status_changed": 0,
            "verification_changed": 0,
            "lifecycle_changed": 0,
            "superseded": 0,
            "potential_change": 0,
            "uncertain": 0,
        }
        for ch in changes:
            counts[ch.primary_change] = counts.get(ch.primary_change, 0) + 1
        unresolved = sum(1 for c in conflicts if c.status in {"unresolved", "needs_review"})
        return cls(**counts, unresolved_conflicts=unresolved, total_changes=len(changes))


class GraphNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    version_id: str
    stable_requirement_id: str
    label: str
    status: str
    lifecycle: str
    change_category: ChangeCategory
    evidence: list[SourceEvidence] = Field(default_factory=list)


class GraphEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    source: str
    target: str
    relationship: Literal[
        "common",
        "modified",
        "clarified",
        "supersedes",
        "contradicts",
        "potential_conflict",
        "uncertain_match",
    ]
    explanation: str = ""


class ComparisonGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    summary: ComparisonSummaryCounts
    truncated: bool = False


class VersionComparisonResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    base_version: VersionReference
    target_version: VersionReference
    comparison_status: Literal["complete", "limited", "unsupported_format"]
    semantic_available: bool = False
    changes: list[RequirementChange] = Field(default_factory=list)
    conflicts: list[ConflictItem] = Field(default_factory=list)
    summary: ComparisonSummaryCounts
    warnings: list[str] = Field(default_factory=list)
    graph: ComparisonGraph | None = None


def unsupported_comparison_result(
    *,
    project_id: str,
    base_version: VersionReference,
    target_version: VersionReference,
    reason: str,
) -> VersionComparisonResult:
    return VersionComparisonResult(
        project_id=project_id,
        base_version=base_version,
        target_version=target_version,
        comparison_status="unsupported_format",
        semantic_available=False,
        changes=[],
        conflicts=[],
        summary=ComparisonSummaryCounts(),
        warnings=[reason],
        graph=None,
    )
