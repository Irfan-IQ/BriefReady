"""Pipeline-independent clarification form contracts and answer validation."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class QuestionType(str, Enum):
    SINGLE_CHOICE = "single_choice"
    MULTIPLE_CHOICE = "multiple_choice"
    SHORT_TEXT = "short_text"
    LONG_TEXT = "long_text"
    NUMBER = "number"
    DATE = "date"
    BOOLEAN = "boolean"


class FormStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CLOSED = "closed"
    REVOKED = "revoked"


class OptionDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    label: str = Field(min_length=1, max_length=300)

    @field_validator("label")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("option label cannot be blank")
        return value.strip()


class ValidationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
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

    @model_validator(mode="after")
    def consistent(self) -> "ValidationConfig":
        if self.min_length is not None and self.max_length is not None and self.min_length > self.max_length:
            raise ValueError("min_length cannot exceed max_length")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("minimum cannot exceed maximum")
        if self.min_date is not None and self.max_date is not None and self.min_date > self.max_date:
            raise ValueError("min_date cannot exceed max_date")
        if self.min_selections is not None and self.max_selections is not None and self.min_selections > self.max_selections:
            raise ValueError("min_selections cannot exceed max_selections")
        return self


class QuestionDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_text: str = Field(min_length=1, max_length=2000)
    question_type: QuestionType
    description: str | None = Field(default=None, max_length=4000)
    required: bool = False
    display_order: int = Field(ge=1, le=500)
    options: list[OptionDefinition] = Field(default_factory=list, max_length=100)
    validation_config: ValidationConfig = Field(default_factory=ValidationConfig)
    source_metadata: dict[str, Any] | None = None

    @field_validator("question_text")
    @classmethod
    def text_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question_text cannot be blank")
        return value.strip()

    @model_validator(mode="after")
    def validate_definition(self) -> "QuestionDefinition":
        choice = self.question_type in {QuestionType.SINGLE_CHOICE, QuestionType.MULTIPLE_CHOICE}
        if choice and not self.options:
            raise ValueError("choice questions require options")
        if not choice and self.options:
            raise ValueError("options are only valid for choice questions")
        ids = [option.id for option in self.options]
        labels = [option.label.casefold() for option in self.options]
        if len(ids) != len(set(ids)) or len(labels) != len(set(labels)):
            raise ValueError("option identifiers and labels must be unique")
        if self.question_type == QuestionType.SINGLE_CHOICE and self.validation_config.min_selections not in (None, 0, 1):
            raise ValueError("single choice min_selections must be 0 or 1")
        return self


class QuestionCreate(QuestionDefinition):
    pass


class QuestionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_text: str | None = Field(default=None, min_length=1, max_length=2000)
    question_type: QuestionType | None = None
    description: str | None = Field(default=None, max_length=4000)
    required: bool | None = None
    options: list[OptionDefinition] | None = Field(default=None, max_length=100)
    validation_config: ValidationConfig | None = None


class FormCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=36)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)
    brief_summary: str = Field(default="", max_length=20000)
    expires_at: datetime | None = None
    source_metadata: dict[str, Any] | None = None
    questions: list[QuestionCreate] = Field(default_factory=list, max_length=100)


class FormUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    brief_summary: str | None = Field(default=None, max_length=20000)
    expires_at: datetime | None = None


class OrderUpdate(BaseModel):
    question_ids: list[str] = Field(min_length=1, max_length=100)


class SubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, Any]
    respondent_name: str | None = Field(default=None, max_length=200)
    respondent_email: str | None = Field(default=None, max_length=320)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)


class ReviewUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_status: str = Field(pattern=r"^(unreviewed|reviewed)$")
    developer_note: str | None = Field(default=None, max_length=10000)


class QuestionResponse(QuestionDefinition):
    id: str
    created_at: datetime
    updated_at: datetime


class FormResponse(BaseModel):
    id: str
    project_id: str
    title: str
    description: str
    brief_summary: str
    status: FormStatus
    expires_at: datetime | None
    published_at: datetime | None
    closed_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    updated_at: datetime
    questions: list[QuestionResponse]


class PublishResponse(FormResponse):
    public_token: str


class PublicFormResponse(BaseModel):
    id: str
    title: str
    description: str
    brief_summary: str
    expires_at: datetime | None
    questions: list[QuestionResponse]


class SubmissionResponse(BaseModel):
    id: str
    form_id: str
    respondent_name: str | None
    respondent_email: str | None
    submitted_at: datetime
    answers: dict[str, Any]


class DeveloperSubmissionResponse(SubmissionResponse):
    review_status: str
    reviewed_at: datetime | None
    developer_note: str | None


def validate_answer(question: QuestionDefinition | Any, value: Any) -> Any:
    """Validate one answer against the server-stored question definition."""
    qtype = QuestionType(question.question_type)
    cfg = ValidationConfig.model_validate(question.validation_config or {})
    options = {item.id for item in (question.options or [])}
    if value is None:
        if question.required:
            raise ValueError("required answer is missing")
        return None
    if qtype in {QuestionType.SINGLE_CHOICE, QuestionType.MULTIPLE_CHOICE}:
        other_text = None
        if isinstance(value, dict):
            selected = value.get("selected")
            other_text = value.get("other_text")
        else:
            selected = value if qtype == QuestionType.MULTIPLE_CHOICE else [value]
        if qtype == QuestionType.SINGLE_CHOICE and isinstance(selected, list) and len(selected) == 1:
            selected = selected
        if not isinstance(selected, list) or not selected or any(not isinstance(x, str) for x in selected):
            raise ValueError("choice answer has an invalid shape")
        if len(selected) != len(set(selected)) or any(x not in options and x not in {"__other__", "__unsure__"} for x in selected):
            raise ValueError("choice answer contains an unknown option")
        if "__other__" in selected and not cfg.allow_other:
            raise ValueError("Other is not enabled")
        if "__unsure__" in selected and not cfg.allow_unsure:
            raise ValueError("Not decided yet is not enabled")
        if "__other__" in selected and (not isinstance(value, dict) or not isinstance(other_text, str) or not other_text.strip()):
            raise ValueError("Other requires an object with option and text")
        count = len([x for x in selected if x not in {"__other__", "__unsure__"}])
        if cfg.min_selections is not None and count < cfg.min_selections:
            raise ValueError("too few options selected")
        if cfg.max_selections is not None and count > cfg.max_selections:
            raise ValueError("too many options selected")
        return value
    if qtype in {QuestionType.SHORT_TEXT, QuestionType.LONG_TEXT}:
        if not isinstance(value, str) or (question.required and not value.strip()):
            raise ValueError("answer must be non-blank text")
        if cfg.min_length is not None and len(value) < cfg.min_length or cfg.max_length is not None and len(value) > cfg.max_length:
            raise ValueError("text answer is outside its length limits")
        return value
    if qtype == QuestionType.NUMBER:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("answer must be a finite number")
        if cfg.minimum is not None and value < cfg.minimum or cfg.maximum is not None and value > cfg.maximum:
            raise ValueError("number answer is outside its bounds")
        return value
    if qtype == QuestionType.DATE:
        try:
            parsed = date.fromisoformat(value) if isinstance(value, str) else None
        except ValueError as exc:
            raise ValueError("answer must be an ISO calendar date") from exc
        if parsed is None or (cfg.min_date and parsed < cfg.min_date) or (cfg.max_date and parsed > cfg.max_date):
            raise ValueError("date answer is invalid or outside its bounds")
        return parsed.isoformat()
    if qtype == QuestionType.BOOLEAN:
        if not isinstance(value, bool):
            raise ValueError("answer must be a boolean")
        return value
    raise ValueError("unknown question type")
