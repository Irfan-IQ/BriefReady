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
    requirements: list[ExtractedRequirement]
    candidate_tasks: list[ActionTask]


class BlockedTask(BaseModel):
    task: ActionTask
    blocking_requirement_ids: list[str]


class ActionBriefResult(BaseModel):
    ordered_tasks: list[ActionTask]
    blocked_tasks: list[BlockedTask]
    cycle_task_ids: list[str] = Field(default_factory=list)


class TechnologyWeights(BaseModel):
    fast_deployment: float = Field(default=1 / 3, ge=0, le=1)
    scalability: float = Field(default=1 / 3, ge=0, le=1)
    execution_speed: float = Field(default=1 / 3, ge=0, le=1)

    @model_validator(mode="after")
    def has_weight(self) -> "TechnologyWeights":
        if sum(self.model_dump().values()) <= 0:
            raise ValueError("At least one technology weight must be positive")
        return self


class TechnologyRecommendationInput(BaseModel):
    project_type: Literal["software", "other", "unknown"]
    requirements: list[ExtractedRequirement]
    rule_candidates: list[TechnologyStackCandidate] = Field(default_factory=list)
    gemini_candidates: list[TechnologyStackCandidate] = Field(default_factory=list)
    weights: TechnologyWeights = Field(default_factory=TechnologyWeights)

    @model_validator(mode="after")
    def software_only(self) -> "TechnologyRecommendationInput":
        if self.project_type != "software" and (self.rule_candidates or self.gemini_candidates):
            raise ValueError("Stack candidates are only valid for software projects")
        return self


class TechnologyRecommendationResult(BaseModel):
    ranked_candidates: list[TechnologyStackCandidate]
