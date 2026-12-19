"""Authentication, logout, current user, and guest migration routes."""

from datetime import date, datetime, timezone
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.auth import (
    check_rate_limit,
    clear_session_cookie,
    create_session,
    current_user_required,
    hash_password,
    set_session_cookie,
    verify_dummy_password,
    verify_password,
)
from app.config import Settings, get_settings
from app.db import get_db
from app.models import (
    AnalysisRun,
    BriefVersion,
    Chat,
    GuestMigration,
    Message,
    Project,
    Session as AuthSession,
    User,
    new_id,
    utc_now,
)
from app.schemas import AnalysisResponse, ClientInput

logger = logging.getLogger("briefready.auth")

router = APIRouter(prefix="/auth", tags=["auth"])


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str | None = None
    last_seen_release: str | None = None


class AuthUserResponse(BaseModel):
    user: UserOut


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=120)

    @field_validator("display_name")
    @classmethod
    def clean_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class GuestProjectItem(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=5000)
    shared_context: str | None = Field(default=None, max_length=20000)
    client_name: str | None = Field(default=None, max_length=120)
    project_type: Literal["software", "hardware", "unknown", "other"] = "unknown"
    deadline: date | None = None
    context_files: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class GuestChatItem(BaseModel):
    id: str
    project_id: str | None
    title: str = Field(min_length=1, max_length=120)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class GuestAnalysisItem(BaseModel):
    id: str
    chat_id: str
    source_message_id: str | None = None
    created_at: datetime | None = None
    response: dict[str, Any]
    truncated: bool = False


class GuestBriefItem(BaseModel):
    id: str
    analysis_run_id: str
    version: int = Field(ge=1)
    content: str = Field(min_length=1)
    created_at: datetime | None = None


class GuestKnowledgeItem(BaseModel):
    project_id: str
    shared_context: str = Field(default="", max_length=20000)
    confirmed_requirements: list[dict[str, Any]] = Field(default_factory=list)
    unresolved_requirements: list[dict[str, Any]] = Field(default_factory=list)
    open_questions: list[dict[str, Any]] = Field(default_factory=list)
    latest_brief_markdown: str = ""


class GuestSnapshotRequest(BaseModel):
    version: Literal[1] = 1
    migration_token: str = Field(min_length=1, max_length=128)
    projects: list[GuestProjectItem] = Field(default_factory=list)
    chats: dict[str, list[GuestChatItem]] = Field(default_factory=dict)
    analyses: dict[str, list[GuestAnalysisItem]] = Field(default_factory=dict)
    briefs: dict[str, list[GuestBriefItem]] = Field(default_factory=dict)
    knowledge: dict[str, GuestKnowledgeItem] = Field(default_factory=dict)
    shared_context: dict[str, str] = Field(default_factory=dict)


class GuestMigrateResponse(BaseModel):
    migration_token: str
    projects: dict[str, str]
    chats: dict[str, str]
    analyses: dict[str, str]
    briefs: dict[str, str]
    knowledge: dict[str, str]


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _ensure_tz(value: datetime | None) -> datetime:
    if value is None:
        return utc_now()
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


@router.post("/signup", response_model=AuthUserResponse, status_code=status.HTTP_201_CREATED)
def signup(
    payload: SignupRequest,
    request: Request,
    response: Response,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthUserResponse:
    check_rate_limit(request, bucket="signup")
    email = _normalize_email(str(payload.email))
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    session = create_session(db, user.id, request, settings)
    set_session_cookie(response, session.id, settings)
    return AuthUserResponse(user=UserOut.model_validate(user))


@router.post("/login", response_model=AuthUserResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthUserResponse:
    check_rate_limit(request, bucket="login")
    email = _normalize_email(str(payload.email))
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        verify_dummy_password(payload.password)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    session = create_session(db, user.id, request, settings)
    set_session_cookie(response, session.id, settings)
    return AuthUserResponse(user=UserOut.model_validate(user))


DEMO_EMAIL = "demo@briefready.app"
DEMO_PASSWORD = "briefready-demo"  # noqa: S105 - demo-only credentials, stored as a hash
DEMO_DISPLAY_NAME = "Demo user"
DEMO_PROJECT_NAME = "Demo project — Sample client request"
DEMO_PROJECT_DESCRIPTION = (
    "Walk through BriefReady with a pre-loaded client brief. "
    "Edit anything here — the demo workspace is yours to explore."
)
DEMO_SHARED_CONTEXT = (
    "File: client-request.md\n"
    "We'd like a landing page for our new scheduling product, Pulse. "
    "It should show pricing, collect waitlist emails, and feel modern. "
    "We need it live before our launch event in six weeks."
)
DEMO_CONTEXT_FILES = [
    {"name": "client-request.md", "size": len(DEMO_SHARED_CONTEXT)}
]


def _ensure_demo_project(db: DbSession, user_id: str) -> None:
    existing = db.scalar(
        select(Project).where(Project.user_id == user_id).limit(1)
    )
    if existing is not None:
        return
    project = Project(
        user_id=user_id,
        name=DEMO_PROJECT_NAME,
        description=DEMO_PROJECT_DESCRIPTION,
        client_name="Pulse Scheduling",
        project_type="software",
        shared_context=DEMO_SHARED_CONTEXT,
        context_files=DEMO_CONTEXT_FILES,
    )
    db.add(project)
    db.flush()
    chat = Chat(
        project_id=project.id,
        user_id=user_id,
        title="Walk through a client request",
    )
    db.add(chat)


@router.post("/demo-login", response_model=AuthUserResponse)
def demo_login(
    request: Request,
    response: Response,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthUserResponse:
    """Log into the shared demo account, creating it (and seed project) on first use."""
    check_rate_limit(request, bucket="login")
    user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user is None:
        user = User(
            email=DEMO_EMAIL,
            password_hash=hash_password(DEMO_PASSWORD),
            display_name=DEMO_DISPLAY_NAME,
        )
        db.add(user)
        db.flush()
    _ensure_demo_project(db, user.id)
    db.commit()
    db.refresh(user)
    session = create_session(db, user.id, request, settings)
    set_session_cookie(response, session.id, settings)
    return AuthUserResponse(user=UserOut.model_validate(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    session_id = request.cookies.get(settings.session_cookie_name)
    if session_id:
        db.execute(delete(AuthSession).where(AuthSession.id == session_id))
        db.commit()
    res = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(res, settings)
    return res


@router.get("/me", response_model=AuthUserResponse)
def me(user: User = Depends(current_user_required)) -> AuthUserResponse:
    return AuthUserResponse(user=UserOut.model_validate(user))


class ReleaseAcknowledgement(BaseModel):
    release_id: str = Field(min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")


@router.post("/release-acknowledgement", status_code=status.HTTP_204_NO_CONTENT)
def acknowledge_release(
    payload: ReleaseAcknowledgement,
    user: User = Depends(current_user_required),
    db: DbSession = Depends(get_db),
) -> Response:
    user.last_seen_release = payload.release_id
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/migrate-guest", response_model=GuestMigrateResponse)
def migrate_guest(
    payload: GuestSnapshotRequest,
    current_user: User = Depends(current_user_required),
    db: DbSession = Depends(get_db),
) -> GuestMigrateResponse:
    existing = db.scalar(
        select(GuestMigration).where(
            GuestMigration.user_id == current_user.id,
            GuestMigration.migration_token == payload.migration_token,
        )
    )
    if existing is not None:
        return GuestMigrateResponse.model_validate(existing.id_map_json)

    project_map: dict[str, str] = {}
    chat_map: dict[str, str] = {}
    analysis_map: dict[str, str] = {}
    brief_map: dict[str, str] = {}
    knowledge_map: dict[str, str] = {}

    for guest_project in payload.projects:
        server_project_id = new_id()
        knowledge_entry = payload.knowledge.get(guest_project.id)
        shared_ctx = (
            payload.shared_context.get(guest_project.id)
            if guest_project.id in payload.shared_context
            else (
                knowledge_entry.shared_context
                if knowledge_entry is not None
                else (guest_project.shared_context or "")
            )
        )
        created_at = _ensure_tz(guest_project.created_at)
        updated_at = _ensure_tz(guest_project.updated_at or guest_project.created_at)
        project = Project(
            id=server_project_id,
            user_id=current_user.id,
            name=guest_project.name.strip(),
            description=guest_project.description,
            shared_context=shared_ctx,
            client_name=guest_project.client_name,
            project_type=guest_project.project_type,
            deadline=guest_project.deadline,
            context_files=guest_project.context_files,
            created_at=created_at,
            updated_at=updated_at,
        )
        db.add(project)
        db.flush()
        project_map[guest_project.id] = server_project_id
        if guest_project.id in payload.knowledge or guest_project.id in payload.shared_context or shared_ctx:
            knowledge_map[guest_project.id] = server_project_id

        for guest_chat in payload.chats.get(guest_project.id, []):
            server_chat_id = new_id()
            chat_created = _ensure_tz(guest_chat.created_at)
            chat_updated = _ensure_tz(guest_chat.updated_at or guest_chat.created_at)
            chat = Chat(
                id=server_chat_id,
                project_id=server_project_id,
                user_id=current_user.id,
                title=guest_chat.title.strip(),
                created_at=chat_created,
                updated_at=chat_updated,
            )
            db.add(chat)
            db.flush()
            chat_map[guest_chat.id] = server_chat_id

            for guest_run in payload.analyses.get(guest_chat.id, []):
                server_run_id = new_id()
                parsed_response = AnalysisResponse.model_validate(guest_run.response)
                response_dict = parsed_response.model_dump(mode="json")
                response_dict["analysis_id"] = server_run_id
                client_input: ClientInput = parsed_response.input
                run_created = _ensure_tz(guest_run.created_at)

                message = Message(
                    id=new_id(),
                    chat_id=server_chat_id,
                    role="client",
                    content=client_input.text or "(migrated guest request)",
                    created_at=run_created,
                )
                db.add(message)
                db.flush()

                run = AnalysisRun(
                    id=server_run_id,
                    chat_id=server_chat_id,
                    source_message_id=message.id,
                    input_json=client_input.model_dump(mode="json"),
                    response_json=response_dict,
                    created_at=run_created,
                )
                db.add(run)
                db.flush()
                analysis_map[guest_run.id] = server_run_id

                guest_briefs = sorted(
                    payload.briefs.get(guest_run.id, []),
                    key=lambda item: item.version,
                )
                if guest_briefs:
                    seen_versions: set[int] = set()
                    for guest_brief in guest_briefs:
                        if guest_brief.version in seen_versions:
                            continue
                        seen_versions.add(guest_brief.version)
                        server_brief_id = new_id()
                        db.add(
                            BriefVersion(
                                id=server_brief_id,
                                analysis_run_id=server_run_id,
                                version=guest_brief.version,
                                content=guest_brief.content,
                                created_at=_ensure_tz(guest_brief.created_at),
                            )
                        )
                        brief_map[guest_brief.id] = server_brief_id
                else:
                    db.add(
                        BriefVersion(
                            id=new_id(),
                            analysis_run_id=server_run_id,
                            version=1,
                            content=parsed_response.brief_markdown or "# Draft brief\n",
                            created_at=run_created,
                        )
                    )

    for guest_chat in payload.chats.get("standalone", []):
        server_chat_id = new_id()
        chat_created = _ensure_tz(guest_chat.created_at)
        chat_updated = _ensure_tz(guest_chat.updated_at or guest_chat.created_at)
        db.add(Chat(id=server_chat_id, project_id=None, user_id=current_user.id,
                    title=guest_chat.title.strip(), created_at=chat_created, updated_at=chat_updated))
        db.flush()
        chat_map[guest_chat.id] = server_chat_id
        for guest_run in payload.analyses.get(guest_chat.id, []):
            server_run_id = new_id()
            parsed_response = AnalysisResponse.model_validate(guest_run.response)
            response_dict = parsed_response.model_dump(mode="json")
            response_dict["analysis_id"] = server_run_id
            client_input: ClientInput = parsed_response.input
            run_created = _ensure_tz(guest_run.created_at)
            message = Message(id=new_id(), chat_id=server_chat_id, role="client",
                              content=client_input.text or "(migrated guest request)", created_at=run_created)
            db.add(message)
            db.flush()
            db.add(AnalysisRun(id=server_run_id, chat_id=server_chat_id, source_message_id=message.id,
                               input_json=client_input.model_dump(mode="json"), response_json=response_dict,
                               created_at=run_created))
            db.flush()
            analysis_map[guest_run.id] = server_run_id
            guest_briefs = sorted(payload.briefs.get(guest_run.id, []), key=lambda item: item.version)
            if guest_briefs:
                seen_versions: set[int] = set()
                for guest_brief in guest_briefs:
                    if guest_brief.version in seen_versions:
                        continue
                    seen_versions.add(guest_brief.version)
                    server_brief_id = new_id()
                    db.add(BriefVersion(id=server_brief_id, analysis_run_id=server_run_id,
                                        version=guest_brief.version, content=guest_brief.content,
                                        created_at=_ensure_tz(guest_brief.created_at)))
                    brief_map[guest_brief.id] = server_brief_id
            else:
                db.add(BriefVersion(id=new_id(), analysis_run_id=server_run_id, version=1,
                                    content=parsed_response.brief_markdown or "# Draft brief\n",
                                    created_at=run_created))

    result = GuestMigrateResponse(
        migration_token=payload.migration_token,
        projects=project_map,
        chats=chat_map,
        analyses=analysis_map,
        briefs=brief_map,
        knowledge=knowledge_map,
    )
    db.add(
        GuestMigration(
            user_id=current_user.id,
            migration_token=payload.migration_token,
            id_map_json=result.model_dump(mode="json"),
        )
    )
    db.commit()
    logger.info(
        "Migrated guest snapshot for user %s (%d projects, %d chats, %d runs)",
        current_user.id,
        len(project_map),
        len(chat_map),
        len(analysis_map),
    )
    return result
