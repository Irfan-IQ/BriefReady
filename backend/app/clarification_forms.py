"""Pipeline-independent clarification form contracts and answer validation."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
import math
import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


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

    @field_validator("id")
    @classmethod
    def not_reserved(cls, value: str) -> str:
        if value in {"__other__", "__unsure__"}:
            raise ValueError("reserved option identifiers cannot be used")
        return value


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
        for name in ("minimum", "maximum"):
            value = getattr(self, name)
            if value is not None and not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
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
        cfg = self.validation_config
        if choice and not self.options:
            raise ValueError("choice questions require options")
        if not choice and self.options:
            raise ValueError("options are only valid for choice questions")
        ids = [option.id for option in self.options]
        labels = [option.label.casefold() for option in self.options]
        if len(ids) != len(set(ids)) or len(labels) != len(set(labels)):
            raise ValueError("option identifiers and labels must be unique")
        if not choice and any(getattr(cfg, name) is not None for name in ("min_selections", "max_selections")) or not choice and (cfg.allow_other or cfg.allow_unsure):
            raise ValueError("selection settings only apply to choice questions")
        if self.question_type not in {QuestionType.SHORT_TEXT, QuestionType.LONG_TEXT} and any(getattr(cfg, name) is not None for name in ("min_length", "max_length")):
            raise ValueError("length settings only apply to text questions")
        if self.question_type != QuestionType.NUMBER and any(getattr(cfg, name) is not None for name in ("minimum", "maximum", "unit")):
            raise ValueError("numeric settings only apply to number questions")
        if self.question_type != QuestionType.DATE and any(getattr(cfg, name) is not None for name in ("min_date", "max_date")):
            raise ValueError("date settings only apply to date questions")
        if self.question_type == QuestionType.SINGLE_CHOICE and cfg.max_selections not in (None, 0, 1):
            raise ValueError("single choice max_selections cannot exceed one")
        if choice:
            available = len(self.options) + int(cfg.allow_other) + int(cfg.allow_unsure)
            if cfg.max_selections is not None and cfg.max_selections > available:
                raise ValueError("max_selections exceeds available responses")
            if cfg.min_selections is not None and cfg.min_selections > available:
                raise ValueError("min_selections exceeds available responses")
        if self.source_metadata is not None:
            try:
                if len(json.dumps(self.source_metadata, ensure_ascii=False)) > 32_000:
                    raise ValueError("source_metadata is too large")
            except (TypeError, ValueError) as exc:
                raise ValueError("source_metadata must be JSON-compatible and bounded") from exc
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
    project_id: str | None = Field(default=None, min_length=1, max_length=36)
    chat_id: str | None = Field(default=None, min_length=1, max_length=36)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)
    brief_summary: str = Field(default="", max_length=20000)
    expires_at: datetime | None = None
    source_metadata: dict[str, Any] | None = None
    questions: list[QuestionCreate] = Field(default_factory=list, max_length=100)
    max_submissions: int = Field(default=1, ge=1, le=100)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value

    @field_validator("expires_at")
    @classmethod
    def expiration_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("expires_at must include a timezone")
        return value

    @model_validator(mode="after")
    def require_single_source(self) -> "FormCreate":
        has_project = self.project_id is not None
        has_chat = self.chat_id is not None
        if has_project == has_chat:
            raise ValueError("Exactly one of project_id or chat_id must be provided")
        return self


class FormUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    brief_summary: str | None = Field(default=None, max_length=20000)
    expires_at: datetime | None = None
    max_submissions: int | None = Field(default=None, ge=1, le=100)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("title cannot be null")
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value

    @field_validator("description", "brief_summary")
    @classmethod
    def text_not_null(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("field cannot be null")
        return value

    @field_validator("expires_at")
    @classmethod
    def expiration_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("expires_at must include a timezone")
        return value

    @model_validator(mode="after")
    def reject_explicit_nulls(self) -> "FormUpdate":
        if "max_submissions" in self.model_fields_set and self.max_submissions is None:
            raise ValueError("max_submissions cannot be null")
        return self


class OrderUpdate(BaseModel):
    question_ids: list[str] = Field(min_length=1, max_length=100)


class SubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, Any]
    respondent_name: str | None = Field(default=None, max_length=200)
    respondent_email: EmailStr | None = None
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)


class ReviewUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_status: str = Field(pattern=r"^(unreviewed|reviewed)$")
    developer_note: str | None = Field(default=None, max_length=10000)


class QuestionResponse(QuestionDefinition):
    id: str
    created_at: datetime
    updated_at: datetime


class PublicQuestionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    question_text: str
    description: str | None
    question_type: QuestionType
    required: bool
    display_order: int
    options: list[OptionDefinition]
    validation_config: ValidationConfig


class FormResponse(BaseModel):
    id: str
    project_id: str | None = None
    chat_id: str | None = None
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
    max_submissions: int


class FormSummary(BaseModel):
    id: str
    project_id: str | None = None
    chat_id: str | None = None
    title: str
    status: FormStatus
    expires_at: datetime | None
    published_at: datetime | None
    submission_count: int


class PublishResponse(FormResponse):
    public_token: str
    share_url: str | None = None


class PublicFormResponse(BaseModel):
    id: str
    title: str
    description: str
    brief_summary: str
    expires_at: datetime | None
    questions: list[PublicQuestionResponse]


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
    raw_options = question.options or []
    options = {item.id if isinstance(item, OptionDefinition) else item.get("id") for item in raw_options}
    options.discard(None)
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
        if qtype == QuestionType.SINGLE_CHOICE and not isinstance(selected, list):
            selected = [selected] if isinstance(selected, str) else selected
        if not isinstance(selected, list) or len(selected) == 0 or (qtype == QuestionType.SINGLE_CHOICE and len(selected) != 1) or any(not isinstance(x, str) for x in selected):
            raise ValueError("choice answer has an invalid shape")
        if len(selected) != len(set(selected)) or any(x not in options and x not in {"__other__", "__unsure__"} for x in selected):
            raise ValueError("choice answer contains an unknown option")
        if "__other__" in selected and not cfg.allow_other:
            raise ValueError("Other is not enabled")
        if "__unsure__" in selected and not cfg.allow_unsure:
            raise ValueError("Not decided yet is not enabled")
        if isinstance(value, dict) and set(value) - {"selected", "other_text"}:
            raise ValueError("choice answer contains unknown fields")
        if "__unsure__" in selected and len(selected) != 1:
            raise ValueError("Not decided yet must be selected alone")
        if "__other__" in selected and (not isinstance(value, dict) or not isinstance(other_text, str) or not other_text.strip() or len(other_text) > 1000):
            raise ValueError("Other requires an object with option and text")
        count = len(selected)
        if "__unsure__" in selected:
            return {"selected": ["__unsure__"]}
        if cfg.min_selections is not None and count < cfg.min_selections:
            raise ValueError("too few options selected")
        if cfg.max_selections is not None and count > cfg.max_selections:
            raise ValueError("too many options selected")
        return {"selected": selected, **({"other_text": other_text.strip()} if "__other__" in selected else {})}
    if qtype in {QuestionType.SHORT_TEXT, QuestionType.LONG_TEXT}:
        if not isinstance(value, str) or (question.required and not value.strip()):
            raise ValueError("answer must be non-blank text")
        absolute_max = 500 if qtype == QuestionType.SHORT_TEXT else 10000
        if cfg.min_length is not None and len(value) < cfg.min_length or len(value) > min(cfg.max_length or absolute_max, absolute_max):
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
            parsed = date.fromisoformat(value) if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else None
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
