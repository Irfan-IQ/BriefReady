"""Authentication, email verification, password reset, Google OAuth, and guest migration routes."""

from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Literal

from authlib.integrations.httpx_client import AsyncOAuth2Client
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app import email as email_service
from app.auth import (
    OAUTH_STATE_COOKIE,
    check_rate_limit,
    clear_session_cookie,
    create_session,
    current_user_required,
    hash_password,
    require_auth_configured,
    set_session_cookie,
    sign_email_verification_token,
    sign_oauth_state,
    sign_password_reset_token,
    user_version_stamp,
    verify_dummy_password,
    verify_email_verification_token,
    verify_oauth_state,
    verify_password,
    verify_password_reset_token,
)
from app.config import Settings
from app.db import get_db
from app.models import (
    AnalysisRun,
    BriefVersion,
    Chat,
    GuestMigration,
    Message,
    OAuthIdentity,
    Project,
    Session as AuthSession,
    User,
    new_id,
    utc_now,
)
from app.schemas import AnalysisResponse, ClientInput

logger = logging.getLogger("briefready.auth")

GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    dependencies=[Depends(require_auth_configured)],
)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str | None = None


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


class SignupResponse(BaseModel):
    user_id: str
    verification_required: Literal[True] = True


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=2048)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EmailOnlyRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=1, max_length=2048)
    new_password: str = Field(min_length=8, max_length=128)


class GuestProjectItem(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=5000)
    shared_context: str | None = Field(default=None, max_length=20000)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class GuestChatItem(BaseModel):
    id: str
    project_id: str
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


def _send_verification_email(user: User, settings: Settings) -> None:
    assert settings.auth_token_secret is not None
    token = sign_email_verification_token(user.id, user.email, settings.auth_token_secret)
    verify_url = f"{settings.frontend_url.rstrip('/')}/verify?token={token}"
    body = (
        "Welcome to BriefReady.\n\n"
        f"Verify your email address by opening this link:\n{verify_url}\n\n"
        f"This link expires in {settings.email_verification_token_lifetime_hours} hours."
    )
    email_service.send_email(user.email, "Verify your BriefReady email", body)


def _require_google_oauth(settings: Settings) -> None:
    if not (
        settings.google_oauth_client_id
        and settings.google_oauth_client_secret
        and settings.google_oauth_redirect_uri
    ):
        raise HTTPException(status_code=503, detail="Google OAuth is not configured")


async def exchange_google_code(code: str, settings: Settings) -> dict[str, Any]:
    async with AsyncOAuth2Client(
        client_id=settings.google_oauth_client_id,
        client_secret=settings.google_oauth_client_secret,
        redirect_uri=settings.google_oauth_redirect_uri,
    ) as client:
        token = await client.fetch_token(
            GOOGLE_TOKEN_URL,
            code=code,
            grant_type="authorization_code",
        )
        resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {token['access_token']}"},
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Could not retrieve Google account profile")
    return resp.json()


@router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_201_CREATED)
def signup(
    payload: SignupRequest,
    request: Request,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(require_auth_configured),
) -> SignupResponse:
    check_rate_limit(request, bucket="signup")
    email = _normalize_email(str(payload.email))
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
        email_verified_at=None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    _send_verification_email(user, settings)
    return SignupResponse(user_id=user.id, verification_required=True)


@router.post("/verify-email", response_model=AuthUserResponse)
def verify_email(
    payload: VerifyEmailRequest,
    request: Request,
    response: Response,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(require_auth_configured),
) -> AuthUserResponse:
    assert settings.auth_token_secret is not None
    uid, email = verify_email_verification_token(
        payload.token,
        settings.auth_token_secret,
        settings.email_verification_token_lifetime_hours,
    )
    user = db.get(User, uid)
    if user is None or user.email != _normalize_email(email):
        raise HTTPException(status_code=400, detail="Invalid or expired verification token")

    now = utc_now()
    if user.email_verified_at is None:
        user.email_verified_at = now
        user.updated_at = now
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
    settings: Settings = Depends(require_auth_configured),
) -> AuthUserResponse:
    check_rate_limit(request, bucket="login")
    email = _normalize_email(str(payload.email))
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        verify_dummy_password(payload.password)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user.email_verified_at is None:
        raise HTTPException(status_code=403, detail="Please verify your email before signing in")

    session = create_session(db, user.id, request, settings)
    set_session_cookie(response, session.id, settings)
    return AuthUserResponse(user=UserOut.model_validate(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(require_auth_configured),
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


@router.post("/password-reset/request", status_code=status.HTTP_204_NO_CONTENT)
def request_password_reset(
    payload: EmailOnlyRequest,
    request: Request,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(require_auth_configured),
) -> Response:
    check_rate_limit(request, bucket="password_reset")
    email = _normalize_email(str(payload.email))
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        assert settings.auth_token_secret is not None
        token = sign_password_reset_token(user, settings.auth_token_secret)
        reset_url = f"{settings.frontend_url.rstrip('/')}/reset-password?token={token}"
        body = (
            "A password reset was requested for your BriefReady account.\n\n"
            f"Choose a new password here:\n{reset_url}\n\n"
            f"This link expires in {settings.password_reset_token_lifetime_hours} hour(s). "
            "If you did not request this, you can ignore this email."
        )
        email_service.send_email(user.email, "Reset your BriefReady password", body)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    request: Request,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(require_auth_configured),
) -> Response:
    check_rate_limit(request, bucket="password_reset")
    assert settings.auth_token_secret is not None
    uid, token_ts = verify_password_reset_token(
        payload.token,
        settings.auth_token_secret,
        settings.password_reset_token_lifetime_hours,
    )
    user = db.get(User, uid)
    if user is None or user_version_stamp(user) != token_ts:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token")

    now = utc_now()
    next_updated = max(now, _ensure_tz(user.updated_at) + timedelta(seconds=1))
    user.password_hash = hash_password(payload.new_password)
    if user.email_verified_at is None:
        user.email_verified_at = now
    user.updated_at = next_updated

    current_cookie = request.cookies.get(settings.session_cookie_name)
    if current_cookie:
        db.execute(
            delete(AuthSession).where(
                AuthSession.user_id == user.id,
                AuthSession.id != current_cookie,
            )
        )
    else:
        db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/resend-verification", status_code=status.HTTP_204_NO_CONTENT)
def resend_verification(
    payload: EmailOnlyRequest,
    request: Request,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(require_auth_configured),
) -> Response:
    check_rate_limit(request, bucket="signup")
    email = _normalize_email(str(payload.email))
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and user.email_verified_at is None:
        _send_verification_email(user, settings)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/google/start")
def google_start(settings: Settings = Depends(require_auth_configured)) -> RedirectResponse:
    _require_google_oauth(settings)
    assert settings.auth_token_secret is not None
    client = AsyncOAuth2Client(
        client_id=settings.google_oauth_client_id,
        client_secret=settings.google_oauth_client_secret,
        redirect_uri=settings.google_oauth_redirect_uri,
    )
    authorization_url, state = client.create_authorization_url(
        GOOGLE_AUTHORIZE_URL,
        scope="openid email profile",
        prompt="select_account",
    )
    signed_state = sign_oauth_state(state, settings.auth_token_secret)
    redirect = RedirectResponse(authorization_url, status_code=status.HTTP_302_FOUND)
    redirect.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=signed_state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        path="/",
    )
    return redirect


@router.get("/google/callback")
async def google_callback(
    request: Request,
    state: str = "",
    code: str = "",
    error: str = "",
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(require_auth_configured),
) -> RedirectResponse:
    _require_google_oauth(settings)
    assert settings.auth_token_secret is not None
    signed_cookie = request.cookies.get(OAUTH_STATE_COOKIE, "")
    if not state or not signed_cookie:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")
    expected_state = verify_oauth_state(signed_cookie, settings.auth_token_secret)
    if state != expected_state:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    if error or not code:
        denied = RedirectResponse(
            f"{settings.frontend_url.rstrip('/')}/login?error=google_denied",
            status_code=status.HTTP_302_FOUND,
        )
        denied.delete_cookie(key=OAUTH_STATE_COOKIE, path="/")
        return denied

    profile = await exchange_google_code(code, settings)
    subject = str(profile.get("sub") or "").strip()
    raw_email = str(profile.get("email") or "").strip()
    if not subject or not raw_email or profile.get("email_verified") is False:
        raise HTTPException(status_code=400, detail="Google account did not supply a verified email")

    email = _normalize_email(raw_email)
    display_name = (str(profile.get("name") or "").strip()[:120]) or None
    now = utc_now()

    identity = db.scalar(
        select(OAuthIdentity).where(
            OAuthIdentity.provider == "google",
            OAuthIdentity.subject == subject,
        )
    )
    if identity is not None:
        user = db.get(User, identity.user_id)
        if user is None:
            raise HTTPException(status_code=400, detail="Linked user account was not found")
        if user.email_verified_at is None:
            user.email_verified_at = now
            user.updated_at = now
    else:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                email=email,
                password_hash=None,
                display_name=display_name,
                email_verified_at=now,
            )
            db.add(user)
            db.flush()
        else:
            if user.email_verified_at is None:
                user.email_verified_at = now
                user.updated_at = now
            if not user.display_name and display_name:
                user.display_name = display_name
                user.updated_at = now
        db.add(
            OAuthIdentity(
                user_id=user.id,
                provider="google",
                subject=subject,
                email=email,
            )
        )
    db.commit()
    db.refresh(user)

    session = create_session(db, user.id, request, settings)
    redirect = RedirectResponse(
        f"{settings.frontend_url.rstrip('/')}/app",
        status_code=status.HTTP_302_FOUND,
    )
    set_session_cookie(redirect, session.id, settings)
    redirect.delete_cookie(key=OAUTH_STATE_COOKIE, path="/")
    return redirect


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
