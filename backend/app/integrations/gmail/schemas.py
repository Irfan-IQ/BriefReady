from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.platform_schemas import AnalysisRunRead


class ConnectionStatus(BaseModel):
    connected: bool
    email: str | None = None
    scopes: list[str] = Field(default_factory=list)


class ConnectResponse(BaseModel):
    authorization_url: str


class EmailSummary(BaseModel):
    id: str
    thread_id: str
    sender_name: str = ""
    sender_email: str = ""
    recipients: list[str] = Field(default_factory=list)
    subject: str = ""
    timestamp: datetime | None = None
    snippet: str = ""
    unread: bool = False
    has_attachments: bool = False


class EmailDetail(EmailSummary):
    body_text: str = ""
    message_id_header: str | None = None
    references_header: str | None = None
    reply_to: str | None = None


class EmailPage(BaseModel):
    messages: list[EmailSummary]
    next_page_token: str | None = None
    result_size_estimate: int = 0


class ThreadDetail(BaseModel):
    id: str
    messages: list[EmailDetail]


class ImportRequest(BaseModel):
    project_id: str
    chat_id: str
    source_type: Literal["message", "thread"]
    source_id: str = Field(min_length=1, max_length=128)
    project_type: Literal["software", "hardware", "other", "unknown"] = "unknown"
    reanalyze: bool = False


class ImportResponse(BaseModel):
    imported: bool
    source_key: str
    source_metadata: dict
    analysis: AnalysisRunRead


class ReplyPreviewRequest(BaseModel):
    project_id: str
    chat_id: str
    analysis_id: str


class ReplyPreview(BaseModel):
    recipient: str
    subject: str
    body: str
    original_message_id: str
    thread_id: str
    project_id: str
    analysis_id: str
    question_ids: list[str]


class DraftCreateRequest(ReplyPreview):
    idempotency_key: str = Field(min_length=8, max_length=128)


class DraftUpdateRequest(ReplyPreview):
    pass


class DraftResponse(BaseModel):
    draft_id: str
    created: bool
