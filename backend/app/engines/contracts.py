"""Inputs and outputs for the next independent engines. No algorithms here."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas import ActionTask, ClarificationQuestion, ExtractedRequirement, TechnologyStackCandidate


class ClarificationWeights(BaseModel):
    business_impact: float = Field(default=0.25, ge=0, le=1)
    dependency_blocking: float = Field(default=0.25, ge=0, le=1)
    urgency: float = Field(default=0.20, ge=0, le=1)
    scope_ambiguity: float = Field(default=0.15, ge=0, le=1)
    rework_risk: float = Field(default=0.15, ge=0, le=1)

    @model_validator(mode="after")
    def has_weight(self) -> "ClarificationWeights":
        if sum(self.model_dump().values()) <= 0:
            raise ValueError("At least one clarification weight must be positive")
        return self


class ClarificationRankingInput(BaseModel):
    questions: list[ClarificationQuestion]
    requirements: list[ExtractedRequirement] = Field(default_factory=list)
    weights: ClarificationWeights = Field(default_factory=ClarificationWeights)


class RankedClarification(BaseModel):
    question_id: str
    question: str
    rank: int = Field(ge=1)
    score: float = Field(ge=0, le=1)
    criterion_scores: dict[str, float]
    weights: dict[str, float]
    priority_category: Literal["high", "medium", "low"]
    explanation: str


class ClarificationRankingResult(BaseModel):
    ranked: list[RankedClarification]
    warnings: list[str] = Field(default_factory=list)


class ActionBriefInput(BaseModel):
    requirements: list[ExtractedRequirement] = Field(default_factory=list)
    candidate_tasks: list[ActionTask] = Field(default_factory=list)
    clarification_question_ids: list[str] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    semantic_matches: dict[str, list[str]] = Field(default_factory=dict)


class BlockedTask(BaseModel):
    task: ActionTask
    blocking_requirement_ids: list[str] = Field(default_factory=list)
    blocking_clarification_ids: list[str] = Field(default_factory=list)
    blocking_task_ids: list[str] = Field(default_factory=list)
    reason: str = ""


class GraphNode(BaseModel):
    id: str
    title: str
    level: int = Field(ge=0)
    category: str
    blocked: bool = False


class GraphEdge(BaseModel):
    source: str
    target: str


class ActionBriefResult(BaseModel):
    tasks: list[ActionTask] = Field(default_factory=list)
    ordered_tasks: list[ActionTask] = Field(default_factory=list)
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    dependency_levels: list[list[str]] = Field(default_factory=list)
    parallel_groups: list[list[str]] = Field(default_factory=list)
    blocked_tasks: list[BlockedTask] = Field(default_factory=list)
    cycle_task_ids: list[str] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)


class TechnologyWeights(BaseModel):
    dev_speed: float = Field(default=0.2, ge=0, le=1)
    deployment_simplicity: float = Field(default=0.15, ge=0, le=1)
    scalability: float = Field(default=0.2, ge=0, le=1)
    cost_efficiency: float = Field(default=0.15, ge=0, le=1)
    maintainability: float = Field(default=0.2, ge=0, le=1)
    team_familiarity: float = Field(default=0.1, ge=0, le=1)

    @model_validator(mode="after")
    def has_weight(self) -> "TechnologyWeights":
        if sum(self.model_dump().values()) <= 0:
            raise ValueError("At least one technology weight must be positive")
        return self


class TechnologyRecommendationInput(BaseModel):
    project_type: Literal["software", "other", "unknown"] = "software"
    requirements: list[ExtractedRequirement] = Field(default_factory=list)
    semantic_tags: dict[str, list[str]] = Field(default_factory=dict)
    rule_candidates: list[TechnologyStackCandidate] = Field(default_factory=list)
    gemini_candidates: list[TechnologyStackCandidate] = Field(default_factory=list)
    team_familiarity: dict[str, float] = Field(default_factory=dict, description="Optional 0-1 familiarity by technology name")
    weights: TechnologyWeights = Field(default_factory=TechnologyWeights)

    @model_validator(mode="after")
    def software_only(self) -> "TechnologyRecommendationInput":
        if self.project_type != "software" and (self.rule_candidates or self.gemini_candidates):
            raise ValueError("Stack candidates are only valid for software projects")
        return self


class TechnologyRecommendationResult(BaseModel):
    ranked_candidates: list[TechnologyStackCandidate] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
