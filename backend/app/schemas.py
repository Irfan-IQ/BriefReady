"""Public JSON contract; keep frontend/src/types/api.ts in sync."""

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class RequirementStatus(StrEnum):
    CONFIRMED = "confirmed"
    UNCLEAR = "unclear"
    MISSING = "missing"


class RequirementCategory(StrEnum):
    DELIVERABLE = "deliverable"
    FEATURE = "feature"
    CONSTRAINT = "constraint"
    DEADLINE = "deadline"
    RESPONSIBILITY = "responsibility"
    OTHER = "other"


class ClientInput(BaseModel):
    text: str = Field(min_length=1, description="Original pasted request, unchanged")
    source_id: str = "client_request"
    project_type: Literal["software", "hardware", "other", "unknown"] = "unknown"


class SourceEvidence(BaseModel):
    source_id: str
    quote: str = Field(min_length=1)
    start: int = Field(ge=0, description="Zero-based character offset, inclusive")
    end: int = Field(gt=0, description="Zero-based character offset, exclusive")

    @model_validator(mode="after")
    def valid_span(self) -> "SourceEvidence":
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        return self


class ExtractedRequirement(BaseModel):
    id: str
    stable_id: str | None = None
    change_type: Literal["new", "unchanged", "clarified", "possible_change"] | None = None
    category: RequirementCategory
    statement: str = Field(min_length=1)
    status: RequirementStatus
    confidence: float = Field(ge=0, le=1)
    evidence: list[SourceEvidence] = Field(default_factory=list)
    modality: Literal["required", "preferred", "optional", "conditional", "prohibited", "undecided"] | None = None
    polarity: Literal["positive", "negative"] | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    verification: dict | None = None

    @model_validator(mode="after")
    def evidence_matches_status(self) -> "ExtractedRequirement":
        if self.status == RequirementStatus.MISSING and self.evidence and self.modality is None:
            raise ValueError("missing decisions cannot cite absent text")
        if self.status != RequirementStatus.MISSING and not self.evidence:
            raise ValueError("confirmed and unclear requirements need evidence")
        return self


class ExtractorResult(BaseModel):
    extractor: Literal["gemini", "spacy", "regex"]
    requirements: list[ExtractedRequirement] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ClarificationOptionSpec(BaseModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    label: str = Field(min_length=1, max_length=300)

    @field_validator("id")
    @classmethod
    def not_reserved(cls, value: str) -> str:
        if value in {"__other__", "__unsure__"}:
            raise ValueError("reserved option identifiers cannot be used")
        return value

    @field_validator("label")
    @classmethod
    def non_blank_label(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("option label cannot be blank")
        return value.strip()


class ClarificationValidationSpec(BaseModel):
    min_length: int | None = Field(default=None, ge=0, le=10000)
    max_length: int | None = Field(default=None, ge=0, le=10000)
    minimum: float | None = None
    maximum: float | None = None
    min_date: date | None = None
    max_date: date | None = None
    min_selections: int | None = Field(default=None, ge=0, le=100)
    max_selections: int | None = Field(default=None, ge=0, le=100)
    allow_other: bool = False
    allow_unsure: bool = False
    unit: str | None = Field(default=None, max_length=40)


class ClarificationAnswerSpec(BaseModel):
    question_type: Literal[
        "single_choice",
        "multiple_choice",
        "short_text",
        "long_text",
        "number",
        "date",
        "boolean",
    ]
    options: list[ClarificationOptionSpec] = Field(default_factory=list, max_length=100)
    validation_config: ClarificationValidationSpec = Field(default_factory=ClarificationValidationSpec)


class ClarificationQuestion(BaseModel):
    id: str
    question: str = Field(min_length=1)
    priority: int = Field(ge=1, le=3, description="1 is highest priority")
    requirement_ids: list[str] = Field(default_factory=list)
    reason: str = Field(default="", description="Why the question is necessary for this client request")
    ambiguity: Literal["missing", "unclear", "conflict"] = "missing"
    blocking: bool = Field(default=False, description="True when the answer blocks implementation")
    suggested_format: str | None = Field(default=None, description="Suggested response format or example")
    answer_spec: ClarificationAnswerSpec | None = Field(
        default=None,
        description="Optional structured input specification compatible with clarification forms",
    )

    @field_validator("answer_spec", mode="before")
    @classmethod
    def coerce_malformed_answer_spec(cls, value: object) -> object:
        if value is None or isinstance(value, ClarificationAnswerSpec):
            return value
        try:
            return ClarificationAnswerSpec.model_validate(value)
        except Exception:
            return None


class ActionTask(BaseModel):
    id: str
    title: str = Field(min_length=1)
    description: str
    priority: int = Field(ge=1, le=3)
    depends_on: list[str] = Field(default_factory=list)
    requirement_ids: list[str] = Field(default_factory=list)
    category: Literal["discovery", "design", "build", "integration", "testing", "launch", "other"] = "other"
    blocking_clarification_ids: list[str] = Field(default_factory=list)
    explanation: str = ""
    blocked: bool = False
    blocked_reason: str = ""
    conditional: bool = False
    preference: bool = False


class TechnologyComponent(BaseModel):
    role: Literal["frontend", "backend", "database", "auth", "deployment", "realtime", "storage", "ai",
                  "mobile", "orchestration", "transformation", "warehouse", "internal_tool"]
    name: str
    description: str = ""


class TechnologyStackCandidate(BaseModel):
    id: str
    name: str
    rationale: str
    score: float | None = Field(default=None, ge=0, le=100)
    criterion_scores: dict[str, float] = Field(default_factory=dict)
    requirement_ids: list[str] = Field(default_factory=list)
    components: list[TechnologyComponent] = Field(default_factory=list)
    advantages: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    compatibility_warnings: list[str] = Field(default_factory=list)
    source: Literal["rule", "gemini"] = "rule"


class VerificationIssue(BaseModel):
    checker: Literal["spacy", "regex"]
    kind: Literal["unsupported_value", "contradiction", "unsupported_entity", "unverified_capability"]
    message: str
    generated_quote: str
    source_quote: str | None = None
    requirement_id: str | None = None


class RevisionAttempt(BaseModel):
    attempt: int
    issues_before: float
    issues_after: float | None = None
    accepted: bool = False
    outcome: str


class RequirementVerificationResult(BaseModel):
    requirement_id: str
    state: Literal["pending", "supported", "contradicted", "unsupported", "uncertain", "not_applicable"]
    cited_evidence_ids: list[str] = Field(default_factory=list)
    retrieved_evidence_ids: list[str] = Field(default_factory=list)
    deterministic_findings: list[str] = Field(default_factory=list)
    semantic_relationship: Literal["entailment", "contradiction", "neutral", "conflict", "unavailable"] | None = None
    nli_scores: dict[str, float] = Field(default_factory=dict)
    method: str
    severity: Literal["none", "info", "warning", "error"] = "none"
    explanation: str


class CoverageFinding(BaseModel):
    source_id: str
    segment_id: str
    source_quote: str
    state: Literal["covered", "potential_omission", "uncertain"]
    matched_requirement_ids: list[str] = Field(default_factory=list)
    explanation: str


class VerificationReport(BaseModel):
    status: Literal["not_run", "passed", "needs_review", "limited"] = "not_run"
    issues: list[VerificationIssue] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    initial_issue_count: float | None = None
    revision_attempts: int = 0
    revision_history: list[RevisionAttempt] = Field(default_factory=list)
    revision_stop_reason: str | None = None
    requirement_results: list[RequirementVerificationResult] = Field(default_factory=list)
    coverage_findings: list[CoverageFinding] = Field(default_factory=list)
    semantic_available: bool | None = None
    processing_ms: float | None = None
    stage_timings_ms: dict[str, float] = Field(default_factory=dict)


class AnalysisResponse(BaseModel):
    analysis_id: str
    chat_title: str = Field(default="", description="Short title for a chat based on this client request")
    analysis_status: Literal["complete", "degraded", "mock"] = "complete"
    warnings: list[str] = Field(default_factory=list)
    input: ClientInput
    requirements: list[ExtractedRequirement]
    extractor_results: list[ExtractorResult]
    questions: list[ClarificationQuestion]
    tasks: list[ActionTask]
    stack_candidates: list[TechnologyStackCandidate]
    brief_markdown: str
    action_draft_markdown: str = ""
    verification: VerificationReport = Field(default_factory=VerificationReport)
