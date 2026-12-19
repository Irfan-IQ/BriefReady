"""Directional comparison contracts for canonical project versions."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.version_tracking.snapshots import SnapshotRequirement

ChangeType = Literal["common", "added", "removed", "modified", "clarified", "superseded", "rejected", "uncertain"]
MatchMethod = Literal["stable_id", "explicit_supersession", "exact_content", "semantic_equivalence",
                      "semantic_clarification", "unresolved"]


class RequirementChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    change_type: ChangeType
    match_method: MatchMethod
    base: SnapshotRequirement | None = None
    target: SnapshotRequirement | None = None
    flags: list[Literal["statement", "category", "status", "verification", "lifecycle", "modality",
                        "polarity", "relationships", "evidence"]] = Field(default_factory=list)
    explanation: str
    similarity_score: float | None = None


class PotentialConflict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    base_requirement_id: str | None = None
    target_requirement_id: str
    related_requirement_id: str
    source: Literal["ledger", "semantic", "revision"]
    classification: Literal["unresolved", "intentional_revision", "resolved", "uncertain"]
    explanation: str
    review_recommended: bool = False
    evidence: list[dict] = Field(default_factory=list)


class ComparisonSummary(BaseModel):
    common: int = 0
    added: int = 0
    removed: int = 0
    modified: int = 0
    clarified: int = 0
    superseded: int = 0
    rejected: int = 0
    uncertain: int = 0
    unresolved_conflicts: int = 0


class GraphNode(BaseModel):
    id: str
    version_id: str
    stable_requirement_id: str
    label: str
    status: str
    lifecycle: str
    change_type: ChangeType


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    relationship: Literal["common", "modified", "clarified", "supersedes", "contradicts",
                          "potential_conflict", "uncertain_match"]
    explanation: str


class ComparisonGraph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    summary: ComparisonSummary


class VersionComparison(BaseModel):
    project_id: str
    base_version_id: str
    target_version_id: str
    snapshot_format: str
    schema_version: int
    comparison_status: Literal["complete", "limited"]
    semantic_status: Literal["available", "off", "unavailable", "bounded", "timed_out"]
    changes: list[RequirementChange]
    conflicts: list[PotentialConflict]
    summary: ComparisonSummary
    warnings: list[str] = Field(default_factory=list)
    graph: ComparisonGraph | None = None
