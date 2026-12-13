from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import ClarificationQuestion, RequirementCategory, RequirementStatus


class Finding(BaseModel):
    """A proposed finding. Evidence is still untrusted until validated."""

    topic: str = Field(min_length=1, description="Short stable subject, such as deadline or online ordering")
    value: str = Field(min_length=1, description="Canonical value; required/excluded for binary features")
    category: RequirementCategory
    statement: str = Field(min_length=1)
    evidence_quote: str = Field(min_length=1)
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=0)
    confidence: float = Field(default=0.8, ge=0, le=1)
    vague: bool = False


class GeminiExtraction(BaseModel):
    title: str = Field(default="", description="Short title summarizing the client's request")
    findings: list[Finding] = Field(default_factory=list)


class BriefRequirement(BaseModel):
    """An LLM-authored requirement; code does not infer its status or wording."""

    id: str = Field(min_length=1)
    category: RequirementCategory
    statement: str = Field(min_length=1)
    status: RequirementStatus
    confidence: float = Field(default=0.8, ge=0, le=1)
    evidence_quotes: list[str] = Field(default_factory=list)


class GeminiBrief(BaseModel):
    title: str = ""
    brief_markdown: str = Field(min_length=1, description="The final client-specific Markdown brief displayed verbatim to the user")
    requirements: list[BriefRequirement]
    questions: list[ClarificationQuestion]


class Reconciliation(BaseModel):
    topic: str
    explanation: str
    question: str
    resolution: Literal["unclear", "prefer_supported"] = "unclear"
    selected_quote: str | None = None


class ReconciliationBatch(BaseModel):
    conflicts: list[Reconciliation] = Field(default_factory=list)


@dataclass(frozen=True)
class NormalizedInput:
    source_text: str
    markdown: str
    source_id: str


@dataclass
class SpacyOutput:
    findings: list[Finding] = field(default_factory=list)
    entities: list[tuple[str, str]] = field(default_factory=list)
    verb_object_pairs: list[tuple[str, str]] = field(default_factory=list)
    candidate_tasks: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Conflict:
    topic: str
    findings: list[Finding]
    sources: list[str]
    kind: Literal["client_contradiction", "extractor_disagreement"] = "client_contradiction"
