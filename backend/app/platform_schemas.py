from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas import AnalysisResponse, ClientInput
from app.schemas import ActionTask, ClarificationQuestion, ExtractedRequirement, TechnologyStackCandidate
from app.analysis.project_ledger import ProjectRequirementRecord


class ProjectContextFile(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0)


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=5000)
    client_name: str | None = Field(default=None, max_length=120)
    project_type: Literal["software", "hardware", "unknown", "other"] = "unknown"
    deadline: date | None = None
    shared_context: str = Field(default="", max_length=20000)
    context_files: list[ProjectContextFile] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name cannot be blank")
        return value


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    shared_context: str | None = Field(default=None, max_length=20000)
    client_name: str | None = Field(default=None, max_length=120)
    project_type: Literal["software", "hardware", "unknown", "other"] | None = None
    deadline: date | None = None
    context_files: list[ProjectContextFile] | None = None
    rejected_metadata: list[Literal["client_name", "project_type", "deadline"]] | None = None

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("name cannot be blank")
        return value.strip() if value is not None else None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    description: str
    shared_context: str = ""
    client_name: str | None = None
    project_type: Literal["software", "hardware", "unknown", "other"] = "unknown"
    deadline: date | None = None
    context_files: list[ProjectContextFile] = Field(default_factory=list)
    metadata_state: dict = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ProjectContextUpdate(BaseModel):
    shared_context: str = Field(default="", max_length=20000)


class ProjectContextRead(BaseModel):
    project_id: str
    shared_context: str


class ProjectKnowledgeRead(BaseModel):
    project_id: str
    shared_context: str
    confirmed_requirements: list
    unresolved_requirements: list
    open_questions: list
    latest_brief_markdown: str


class ChatCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value


class ChatUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value


class ChatRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str | None
    title: str
    created_at: datetime
    updated_at: datetime


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    chat_id: str
    role: str
    content: str
    created_at: datetime


class AnalysisRunRead(BaseModel):
    id: str
    chat_id: str
    source_message_id: str
    created_at: datetime
    response: AnalysisResponse


class ProjectRequirementLedgerRead(BaseModel):
    project_id: str
    records: list[ProjectRequirementRecord]
    requirements: list[ExtractedRequirement]
    questions: list[ClarificationQuestion]
    tasks: list[ActionTask]
    stack_candidates: list[TechnologyStackCandidate]
    brief_markdown: str


class ProjectRequirementResolution(BaseModel):
    decision: Literal["accept", "reject"]
    expected_history_length: int = Field(ge=1)


class AnalysisRunSummary(BaseModel):
    id: str
    chat_id: str
    source_message_id: str
    created_at: datetime
    input_preview: str


class BriefVersionCreate(BaseModel):
    content: str = Field(min_length=1)
    base_version: int = Field(ge=1)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content cannot be blank")
        return value


class BriefVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    analysis_run_id: str
    version: int
    content: str
    created_at: datetime
    origin: Literal["generated", "user_authored"] = "generated"

    @model_validator(mode="after")
    def label_origin(self):
        self.origin = "generated" if self.version == 1 else "user_authored"
        return self


class QuickAnalysisRequest(BaseModel):
    project_id: str | None = None
    chat_id: str | None = None
    input: ClientInput
    request_token: str = Field(min_length=1, max_length=128)


class QuickAnalysisResponse(BaseModel):
    project_id: str | None
    chat_id: str
    created_project: bool
    created_chat: bool
    run: AnalysisRunRead
