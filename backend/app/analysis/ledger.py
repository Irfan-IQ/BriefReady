"""Canonical, validated requirement records and controlled updates."""

from enum import StrEnum
from pydantic import BaseModel, Field, model_validator

from app.analysis.question_specs import validate_answer_spec
from app.analysis.segments import SourceSegment, resolve_evidence
from app.schemas import ClarificationQuestion, ExtractedRequirement, RequirementCategory, RequirementStatus


class Modality(StrEnum):
    REQUIRED = "required"
    PREFERRED = "preferred"
    OPTIONAL = "optional"
    CONDITIONAL = "conditional"
    PROHIBITED = "prohibited"
    UNDECIDED = "undecided"


class VerificationState(StrEnum):
    PENDING = "pending"
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    UNSUPPORTED = "unsupported"
    UNCERTAIN = "uncertain"
    NOT_APPLICABLE = "not_applicable"


class ClaimVerification(BaseModel):
    state: VerificationState = VerificationState.PENDING
    method: str | None = None
    issues: list[str] = Field(default_factory=list)


class AtomicRequirement(BaseModel):
    id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    category: RequirementCategory
    status: RequirementStatus
    modality: Modality
    polarity: str = Field(pattern="^(positive|negative)$")
    evidence_ids: list[str] = Field(default_factory=list)
    gap_origin: str | None = Field(default=None, pattern="^(explicit|inferred)$")
    clarification_needed: bool = False
    verification: ClaimVerification = Field(default_factory=ClaimVerification)


class DraftStep(BaseModel):
    id: str = Field(min_length=1)
    depends_on: list[str] = Field(default_factory=list)
    blocking_clarification_ids: list[str] = Field(default_factory=list)
    requirement_ids: list[str] = Field(min_length=1)
    heading: str = Field(min_length=1)
    instructions: str = Field(min_length=1)
    completion_check: str = Field(min_length=1)


class AtomicExtraction(BaseModel):
    title: str = ""
    objective: str = ""
    requirements: list[AtomicRequirement] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    action_draft: list[DraftStep] = Field(default_factory=list)


class RequirementLedger(BaseModel):
    title: str
    objective: str
    segments: list[SourceSegment]
    requirements: list[AtomicRequirement]
    questions: list[ClarificationQuestion]

    @model_validator(mode="after")
    def consistent(self):
        ids = [item.id for item in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate requirement ID")
        if any(not set(q.requirement_ids) <= set(ids) for q in self.questions):
            raise ValueError("Clarification references unknown requirement")
        return self

    def get(self, requirement_id: str) -> AtomicRequirement | None:
        return next((item for item in self.requirements if item.id == requirement_id), None)

    def filter(self, *, status: RequirementStatus | None = None,
               verification: VerificationState | None = None) -> list[AtomicRequirement]:
        return [item for item in self.requirements if (status is None or item.status == status)
                and (verification is None or item.verification.state == verification)]

    def exclusions(self) -> list[AtomicRequirement]:
        return [item for item in self.requirements if item.polarity == "negative" or item.modality == Modality.PROHIBITED]

    def constraints(self) -> list[AtomicRequirement]:
        return [item for item in self.requirements if item.category in {RequirementCategory.CONSTRAINT, RequirementCategory.DEADLINE}]

    def preferences(self) -> list[AtomicRequirement]:
        return [item for item in self.requirements if item.modality == Modality.PREFERRED]

    def clarifications_for(self, requirement_id: str) -> list[ClarificationQuestion]:
        return [question for question in self.questions if requirement_id in question.requirement_ids]

    def update(self, replacement: AtomicRequirement) -> "RequirementLedger":
        if self.get(replacement.id) is None:
            raise KeyError(replacement.id)
        data = self.model_dump()
        data["requirements"] = [replacement.model_dump() if item.id == replacement.id else item.model_dump()
                                for item in self.requirements]
        return RequirementLedger.model_validate(data)

    def public_requirements(self) -> list[ExtractedRequirement]:
        return [ExtractedRequirement(id=item.id, category=item.category, statement=item.statement,
                                     status=item.status, confidence=0.8,
                                     evidence=resolve_evidence(item.evidence_ids, self.segments),
                                     modality=item.modality, polarity=item.polarity,
                                     evidence_ids=item.evidence_ids, verification=item.verification.model_dump())
                for item in self.requirements]


def build_ledger(extraction: AtomicExtraction, segments: list[SourceSegment]) -> tuple[RequirementLedger, list[str]]:
    valid = []
    warnings = []
    seen = set()
    for item in extraction.requirements:
        try:
            if item.id in seen:
                raise ValueError("duplicate ID")
            if item.status != RequirementStatus.MISSING and not item.evidence_ids:
                raise ValueError("source evidence required")
            if item.status == RequirementStatus.MISSING and item.evidence_ids and item.gap_origin != "explicit":
                raise ValueError("inferred gap cannot cite client evidence")
            if item.modality == Modality.PROHIBITED and item.polarity != "negative":
                raise ValueError("prohibited capability must have negative polarity")
            resolve_evidence(item.evidence_ids, segments)
            seen.add(item.id)
            valid.append(item.model_copy(deep=True, update={"verification": ClaimVerification()}))
        except ValueError as exc:
            warnings.append(f"Requirement {item.id} quarantined: {exc}.")
    ids = {item.id for item in valid}
    questions = []
    for q in extraction.questions:
        if not set(q.requirement_ids) <= ids:
            warnings.append(f"Clarification {q.id} quarantined: invalid requirement reference.")
        else:
            if q.answer_spec is not None:
                q = q.model_copy(update={"answer_spec": validate_answer_spec(q.answer_spec, q.question)})
            questions.append(q)
    return RequirementLedger(title=extraction.title, objective=extraction.objective,
                             segments=segments, requirements=valid, questions=questions), warnings
