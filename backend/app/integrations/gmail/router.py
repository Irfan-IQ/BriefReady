"""Optional Gmail HTTP routes. No route sends mail."""

import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_db
from app.dependencies import get_analysis_provider
from app.integrations.gmail.client import api_request, get_message, get_thread, list_messages
from app.integrations.gmail.exceptions import gmail_error
from app.integrations.gmail.oauth import (
    COOKIE, SCOPES, authorization_url, digest, new_session, require_config, require_connection,
    revoke, session_hash, store_tokens, token_exchange,
)
from app.integrations.gmail.schemas import (
    ConnectResponse, ConnectionStatus, DraftCreateRequest, DraftResponse, DraftUpdateRequest,
    EmailDetail, EmailPage, ImportRequest, ImportResponse, ReplyPreview, ReplyPreviewRequest, ThreadDetail,
)
from app.integrations.gmail.service import create_draft, import_source, preview_reply, update_draft
from app.models import GmailConnection, GmailOAuthState, utc_now
from app.analysis.gemini_provider import GeminiProvider

router = APIRouter(prefix="/api/v1/gmail", tags=["gmail"])


def _check_origin(request: Request, settings: Settings) -> None:
    origin = request.headers.get("origin")
    allowed = set(settings.cors_origins) | {settings.frontend_url.rstrip("/"), str(request.base_url).rstrip("/")}
    if origin and origin.rstrip("/") not in allowed:
        raise gmail_error(403, "gmail_origin_forbidden", "Request origin is not allowed")


def _safe_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise gmail_error(422, "gmail_invalid_id", "Invalid Gmail identifier")
    return value


@router.post("/connect", response_model=ConnectResponse)
def connect(request: Request, response: Response, settings: Settings = Depends(require_config),
            db: Session = Depends(get_db)) -> ConnectResponse:
    _check_origin(request, settings)
    owner = new_session(request, response, settings)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    db.execute(delete(GmailOAuthState).where(GmailOAuthState.expires_at < utc_now()))
    db.add(GmailOAuthState(state_hash=digest(state), session_hash=owner, code_verifier=verifier,
                           expires_at=utc_now() + timedelta(minutes=10)))
    db.commit()
    return ConnectResponse(authorization_url=authorization_url(state, verifier, settings))


@router.get("/callback")
async def callback(request: Request, state: str = "", code: str = "", error: str = "",
                   settings: Settings = Depends(require_config), db: Session = Depends(get_db)) -> RedirectResponse:
    owner = session_hash(request)
    record = db.get(GmailOAuthState, digest(state)) if state else None
    if record is None or record.session_hash != owner or record.expires_at.replace(tzinfo=record.expires_at.tzinfo or utc_now().tzinfo) <= utc_now():
        raise gmail_error(400, "gmail_invalid_state", "Invalid or expired OAuth state")
    verifier = record.code_verifier
    db.delete(record)
    db.commit()
    if error or not code:
        return RedirectResponse(settings.frontend_url.rstrip("/") + "/?" + urlencode({"gmail": "denied"}), status_code=303)
    tokens = await token_exchange({"code": code, "client_id": settings.google_client_id,
                                   "client_secret": settings.google_client_secret, "redirect_uri": settings.google_redirect_uri,
                                   "grant_type": "authorization_code", "code_verifier": verifier})
    granted = set(tokens.get("scope", "").split())
    if not set(SCOPES).issubset(granted):
        raise gmail_error(403, "gmail_missing_scope", "Gmail read and compose permissions are required")
    # Read profile with the newly exchanged token before storing any credential.
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            profile = await client.get("https://gmail.googleapis.com/gmail/v1/users/me/profile",
                                       headers={"Authorization": "Bearer " + tokens["access_token"]})
    except httpx.RequestError as exc:
        raise gmail_error(502, "gmail_network_error", "Gmail profile is unavailable") from exc
    try:
        profile_data = profile.json()
    except ValueError:
        profile_data = {}
    if profile.status_code != 200 or not profile_data.get("emailAddress"):
        raise gmail_error(502, "gmail_profile_error", "Could not verify Gmail account")
    store_tokens(db, owner, tokens, profile_data["emailAddress"], settings)
    return RedirectResponse(settings.frontend_url.rstrip("/") + "/?" + urlencode({"gmail": "connected"}), status_code=303)


@router.get("/status", response_model=ConnectionStatus)
def status(request: Request, settings: Settings = Depends(require_config), db: Session = Depends(get_db)) -> ConnectionStatus:
    if not request.cookies.get(COOKIE):
        return ConnectionStatus(connected=False)
    connection = db.get(GmailConnection, session_hash(request))
    return ConnectionStatus(connected=bool(connection), email=connection.email if connection else None,
                            scopes=connection.scopes.split() if connection else [])


@router.delete("/disconnect", response_model=ConnectionStatus)
async def disconnect(request: Request, settings: Settings = Depends(require_config),
                     db: Session = Depends(get_db)) -> ConnectionStatus:
    _check_origin(request, settings)
    connection = require_connection(request, db)
    await revoke(connection, settings)
    db.delete(connection)
    db.commit()
    return ConnectionStatus(connected=False)


@router.get("/account", response_model=ConnectionStatus)
def account(request: Request, settings: Settings = Depends(require_config), db: Session = Depends(get_db)) -> ConnectionStatus:
    connection = require_connection(request, db)
    return ConnectionStatus(connected=True, email=connection.email, scopes=connection.scopes.split())


@router.get("/messages", response_model=EmailPage)
async def messages(request: Request, q: str = Query(default="", max_length=500),
                   page_token: str | None = Query(default=None, max_length=2048),
                   page_size: int = Query(default=20, ge=1, le=100),
                   settings: Settings = Depends(require_config), db: Session = Depends(get_db)) -> EmailPage:
    require_connection(request, db)
    return await list_messages(request, db, settings, query=q, page_token=page_token, page_size=page_size)


@router.get("/messages/{message_id}", response_model=EmailDetail)
async def message(request: Request, message_id: str, settings: Settings = Depends(require_config),
                  db: Session = Depends(get_db)) -> EmailDetail:
    require_connection(request, db)
    return await get_message(request, db, settings, _safe_id(message_id))


@router.get("/threads/{thread_id}", response_model=ThreadDetail)
async def thread(request: Request, thread_id: str, settings: Settings = Depends(require_config),
                 db: Session = Depends(get_db)) -> ThreadDetail:
    require_connection(request, db)
    return await get_thread(request, db, settings, _safe_id(thread_id))


@router.post("/imports", response_model=ImportResponse, status_code=201)
async def import_email(request: Request, payload: ImportRequest, settings: Settings = Depends(require_config),
                       db: Session = Depends(get_db), provider: GeminiProvider = Depends(get_analysis_provider)) -> ImportResponse:
    _check_origin(request, settings)
    require_connection(request, db)
    _safe_id(payload.source_id)
    return await import_source(request, db, settings, provider, payload)


@router.post("/replies/preview", response_model=ReplyPreview)
async def reply_preview(request: Request, payload: ReplyPreviewRequest, settings: Settings = Depends(require_config),
                        db: Session = Depends(get_db)) -> ReplyPreview:
    _check_origin(request, settings)
    require_connection(request, db)
    return await preview_reply(request, db, settings, payload)


@router.post("/drafts", response_model=DraftResponse, status_code=201)
async def draft_create(request: Request, payload: DraftCreateRequest, settings: Settings = Depends(require_config),
                       db: Session = Depends(get_db)) -> DraftResponse:
    _check_origin(request, settings)
    require_connection(request, db)
    return await create_draft(request, db, settings, payload)


@router.put("/drafts/{draft_id}", response_model=DraftResponse)
async def draft_update(request: Request, draft_id: str, payload: DraftUpdateRequest,
                       settings: Settings = Depends(require_config), db: Session = Depends(get_db)) -> DraftResponse:
    _check_origin(request, settings)
    require_connection(request, db)
    return await update_draft(request, db, settings, _safe_id(draft_id), payload)
