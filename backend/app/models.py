"""Platform persistence models. Extraction code does not depend on these tables."""

from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def new_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


JsonData = JSON().with_variant(JSONB, "postgresql")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    shared_context: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Flagged when shared_context is edited; the analysis pipeline must not
    # treat unreviewed content as trusted project context. Owner-only UI
    # resets it to true after a human review.
    shared_context_reviewed: Mapped[bool] = mapped_column(nullable=False, default=True)
    client_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    project_type: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    context_files: Mapped[list] = mapped_column(JsonData, nullable=False, default=list)
    metadata_state: Mapped[dict] = mapped_column(JsonData, nullable=False, default=dict)
    requirement_ledger: Mapped[list] = mapped_column(JsonData, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    chats: Mapped[list["Chat"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    project: Mapped[Project | None] = relationship(back_populates="chats")
    messages: Mapped[list["Message"]] = relationship(back_populates="chat", cascade="all, delete-orphan")
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(back_populates="chat", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    chat_id: Mapped[str] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    chat: Mapped[Chat] = relationship(back_populates="messages")
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(back_populates="source_message", cascade="all, delete-orphan")


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    chat_id: Mapped[str] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), index=True)
    source_message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    input_json: Mapped[dict] = mapped_column(JsonData, nullable=False)
    response_json: Mapped[dict] = mapped_column(JsonData, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    chat: Mapped[Chat] = relationship(back_populates="analysis_runs")
    source_message: Mapped[Message] = relationship(back_populates="analysis_runs")
    brief_versions: Mapped[list["BriefVersion"]] = relationship(back_populates="analysis_run", cascade="all, delete-orphan")


class BriefVersion(Base):
    __tablename__ = "brief_versions"
    __table_args__ = (UniqueConstraint("analysis_run_id", "version", name="uq_brief_run_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    analysis_run: Mapped[AnalysisRun] = relationship(back_populates="brief_versions")


class ProjectVersion(Base):
    """Immutable, explicitly supplied project-level snapshot."""

    __tablename__ = "project_versions"
    __table_args__ = (
        UniqueConstraint("project_id", "version_number", name="uq_project_version_number"),
        UniqueConstraint("project_id", "idempotency_key", name="uq_project_version_idempotency"),
        CheckConstraint("version_number > 0", name="ck_project_version_positive_number"),
        CheckConstraint("schema_version > 0", name="ck_project_version_positive_schema"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    snapshot_format: Mapped[str] = mapped_column(String(80), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[dict] = mapped_column(JsonData, nullable=False)
    content_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    source_metadata: Mapped[dict | None] = mapped_column(JsonData, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    idempotency_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class GmailConnection(Base):
    __tablename__ = "gmail_connections"

    session_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    access_token: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scopes: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class GmailOAuthState(Base):
    __tablename__ = "gmail_oauth_states"

    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    code_verifier: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GmailImport(Base):
    __tablename__ = "gmail_imports"
    __table_args__ = (UniqueConstraint("session_hash", "chat_id", "source_key", name="uq_gmail_import_source"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    chat_id: Mapped[str] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), nullable=False, index=True)
    source_key: Mapped[str] = mapped_column(String(260), nullable=False)
    source_message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), nullable=False)
    latest_analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    source_metadata: Mapped[dict] = mapped_column(JsonData, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class GmailDraft(Base):
    __tablename__ = "gmail_drafts"
    __table_args__ = (UniqueConstraint("session_hash", "idempotency_key", name="uq_gmail_draft_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    gmail_draft_id: Mapped[str] = mapped_column(String(128), nullable=False)
    body_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_seen_release: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_demo: Mapped[bool] = mapped_column(nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class DemoSession(Base):
    """Tracks isolated demo identities and their expiration lifecycle."""

    __tablename__ = "demo_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)


class QuickAnalysisToken(Base):
    """Idempotency record for POST /api/v1/analyses/quick.

    A replay within the TTL window returns the originally persisted
    project/chat/run instead of creating duplicates.
    """

    __tablename__ = "quick_analysis_tokens"
    __table_args__ = (UniqueConstraint("user_id", "token", name="ux_quick_analysis_token"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(128), nullable=False)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    chat_id: Mapped[str] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), nullable=False)
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class GuestMigration(Base):
    __tablename__ = "guest_migrations"
    __table_args__ = (UniqueConstraint("user_id", "migration_token", name="ux_guest_migration_user_token"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    migration_token: Mapped[str] = mapped_column(String(128), nullable=False)
    id_map_json: Mapped[dict] = mapped_column(JsonData, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ClarificationForm(Base):
    __tablename__ = "clarification_forms"
    __table_args__ = (
        UniqueConstraint("public_token_digest", name="uq_clarification_form_token_digest"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    # Nullable so standalone (project-less) chats can also own clarification forms.
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    # Set when the form is scoped to a single chat (required for standalone forms,
    # optional for project-level forms).
    chat_id: Mapped[str | None] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), nullable=True, index=True)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    brief_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", index=True)
    public_token_digest: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_metadata: Mapped[dict] = mapped_column(JsonData, nullable=False, default=dict)
    max_submissions: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    questions: Mapped[list["ClarificationFormQuestion"]] = relationship(
        back_populates="form", cascade="all, delete-orphan", order_by="ClarificationFormQuestion.display_order"
    )
    submissions: Mapped[list["ClarificationFormSubmission"]] = relationship(
        back_populates="form", cascade="all, delete-orphan"
    )


class ClarificationFormQuestion(Base):
    __tablename__ = "clarification_form_questions"
    __table_args__ = (
        UniqueConstraint("form_id", "display_order", name="uq_clarification_question_order"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    form_id: Mapped[str] = mapped_column(ForeignKey("clarification_forms.id", ondelete="CASCADE"), nullable=False, index=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False)
    required: Mapped[bool] = mapped_column(nullable=False, default=False)
    options: Mapped[list] = mapped_column(JsonData, nullable=False, default=list)
    validation_config: Mapped[dict] = mapped_column(JsonData, nullable=False, default=dict)
    source_metadata: Mapped[dict] = mapped_column(JsonData, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    form: Mapped[ClarificationForm] = relationship(back_populates="questions")
    answers: Mapped[list["ClarificationFormAnswer"]] = relationship(back_populates="question")


class ClarificationFormSubmission(Base):
    __tablename__ = "clarification_form_submissions"
    __table_args__ = (UniqueConstraint("form_id", "idempotency_key", name="uq_clarification_submission_idempotency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    form_id: Mapped[str] = mapped_column(ForeignKey("clarification_forms.id", ondelete="CASCADE"), nullable=False, index=True)
    respondent_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    respondent_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    review_status: Mapped[str] = mapped_column(String(20), nullable=False, default="unreviewed", index=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    developer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    form: Mapped[ClarificationForm] = relationship(back_populates="submissions")
    answers: Mapped[list["ClarificationFormAnswer"]] = relationship(
        back_populates="submission", cascade="all, delete-orphan"
    )


class ClarificationFormAnswer(Base):
    __tablename__ = "clarification_form_answers"
    __table_args__ = (
        UniqueConstraint("submission_id", "question_id", name="uq_clarification_answer_question"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    submission_id: Mapped[str] = mapped_column(ForeignKey("clarification_form_submissions.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("clarification_form_questions.id", ondelete="RESTRICT"), nullable=False, index=True)
    answer_value: Mapped[object] = mapped_column(JsonData, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    submission: Mapped[ClarificationFormSubmission] = relationship(back_populates="answers")
    question: Mapped[ClarificationFormQuestion] = relationship(back_populates="answers")


class ClarificationFormApplication(Base):
    __tablename__ = "clarification_form_applications"
    __table_args__ = (
        UniqueConstraint("submission_id", "idempotency_key", name="uq_clarification_application_idempotency"),
        Index(
            "uq_clarification_application_completed_submission",
            "submission_id",
            unique=True,
            postgresql_where=text("status = 'completed'"),
            sqlite_where=text("status = 'completed'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    submission_id: Mapped[str] = mapped_column(
        ForeignKey("clarification_form_submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    form_id: Mapped[str] = mapped_column(
        ForeignKey("clarification_forms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requested_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    selected_question_ids: Mapped[list] = mapped_column(JsonData, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="processing", index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    selection_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    ledger_baseline_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_id: Mapped[str] = mapped_column(String(36), nullable=False)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resulting_analysis_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True
    )
    result_summary: Mapped[dict] = mapped_column(JsonData, nullable=False, default=dict)
    evidence_manifest: Mapped[dict] = mapped_column(JsonData, nullable=False, default=dict)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
