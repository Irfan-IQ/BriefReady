"""Google OAuth endpoints and encrypted, session-bound token lifecycle."""

import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode, urlparse

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.integrations.gmail.exceptions import gmail_error
from app.models import GmailConnection, GmailOAuthState, utc_now

SCOPE_READ = "https://www.googleapis.com/auth/gmail.readonly"
SCOPE_COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
SCOPES = (SCOPE_READ, SCOPE_COMPOSE)
COOKIE = "briefready_gmail_session"


def require_config(settings: Settings = Depends(get_settings)) -> Settings:
    if not (settings.gmail_enabled and settings.google_client_id and settings.google_client_secret
            and settings.google_redirect_uri and settings.gmail_token_encryption_key):
        raise gmail_error(503, "gmail_unavailable", "Gmail integration is disabled or incomplete")
    try:
        Fernet(settings.gmail_token_encryption_key)
    except (ValueError, TypeError) as exc:
        raise gmail_error(503, "gmail_unavailable", "Gmail encryption key is invalid") from exc
    target = urlparse(settings.frontend_url)
    callback = urlparse(settings.google_redirect_uri)
    if (target.scheme not in {"http", "https"} or not target.netloc or target.username or target.password
            or target.fragment or target.query or target.path not in {"", "/"}):
        raise gmail_error(503, "gmail_unavailable", "FRONTEND_URL must be an HTTP(S) origin")
    if callback.scheme not in {"http", "https"} or not callback.netloc or callback.fragment:
        raise gmail_error(503, "gmail_unavailable", "GOOGLE_REDIRECT_URI is invalid")
    return settings


def cipher(settings: Settings) -> Fernet:
    return Fernet(settings.gmail_token_encryption_key)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def session_hash(request: Request) -> str:
    value = request.cookies.get(COOKIE)
    if not value or len(value) != 64 or any(c not in "0123456789abcdefABCDEF" for c in value):
        raise gmail_error(401, "gmail_session_required", "Connect Gmail in this browser session")
    return digest(value)


def new_session(request: Request, response: Response, settings: Settings) -> str:
    value = request.cookies.get(COOKIE)
    if not value or len(value) != 64 or any(c not in "0123456789abcdefABCDEF" for c in value):
        value = secrets.token_hex(32)
        response.set_cookie(COOKIE, value, httponly=True, secure=settings.gmail_cookie_secure,
                            samesite="lax", max_age=60 * 60 * 24 * 30, path="/api/v1")
    return digest(value)


def authorization_url(state: str, verifier: str, settings: Settings) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {"client_id": settings.google_client_id, "redirect_uri": settings.google_redirect_uri,
              "response_type": "code", "scope": " ".join(SCOPES), "access_type": "offline",
              "prompt": "consent", "state": state, "code_challenge": challenge,
              "code_challenge_method": "S256"}
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)


async def token_exchange(data: dict[str, str]) -> dict:
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post("https://oauth2.googleapis.com/token", data=data)
    except httpx.RequestError as exc:
        raise gmail_error(502, "gmail_network_error", "Google OAuth is unavailable") from exc
    if response.status_code >= 400:
        try:
            data = response.json()
        except ValueError:
            data = {}
        code = data.get("error", "oauth_failed") if isinstance(data, dict) else "oauth_failed"
        raise gmail_error(401 if code == "invalid_grant" else 502, "gmail_auth_expired" if code == "invalid_grant" else "gmail_oauth_error", "Google authorization failed")
    try:
        data = response.json()
    except ValueError as exc:
        raise gmail_error(502, "gmail_oauth_error", "Google returned invalid token data") from exc
    if not isinstance(data, dict) or not data.get("access_token"):
        raise gmail_error(502, "gmail_oauth_error", "Google returned incomplete token data")
    return data


def store_tokens(db: Session, key: str, tokens: dict, email: str, settings: Settings) -> GmailConnection:
    granted = set(tokens.get("scope", "").split())
    if not set(SCOPES).issubset(granted):
        raise gmail_error(403, "gmail_missing_scope", "Gmail read and compose permissions are required")
    fernet = cipher(settings)
    connection = db.get(GmailConnection, key) or GmailConnection(session_hash=key)
    connection.email = email
    connection.access_token = fernet.encrypt(tokens["access_token"].encode()).decode()
    if tokens.get("refresh_token"):
        connection.refresh_token = fernet.encrypt(tokens["refresh_token"].encode()).decode()
    connection.expires_at = utc_now() + timedelta(seconds=max(1, int(tokens.get("expires_in", 3600))))
    connection.scopes = " ".join(sorted(granted))
    db.add(connection)
    db.commit()
    return connection


def require_connection(request: Request, db: Session) -> GmailConnection:
    connection = db.get(GmailConnection, session_hash(request))
    if connection is None:
        raise gmail_error(401, "gmail_not_connected", "Connect Gmail first")
    return connection


async def access_token(request: Request, db: Session, settings: Settings) -> str:
    connection = require_connection(request, db)
    try:
        fernet = cipher(settings)
        if connection.expires_at.replace(tzinfo=connection.expires_at.tzinfo or utc_now().tzinfo) > utc_now() + timedelta(seconds=60):
            return fernet.decrypt(connection.access_token.encode()).decode()
        if not connection.refresh_token:
            raise gmail_error(401, "gmail_auth_expired", "Reconnect Gmail to continue")
        refresh = fernet.decrypt(connection.refresh_token.encode()).decode()
    except InvalidToken as exc:
        raise gmail_error(503, "gmail_token_error", "Stored Gmail credentials cannot be decrypted") from exc
    try:
        tokens = await token_exchange({"client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
                                       "refresh_token": refresh, "grant_type": "refresh_token"})
    except HTTPException as exc:
        if isinstance(exc.detail, dict) and exc.detail.get("code") == "gmail_auth_expired":
            db.delete(connection)
            db.commit()
        raise
    tokens.setdefault("scope", connection.scopes)
    store_tokens(db, connection.session_hash, tokens, connection.email, settings)
    return tokens["access_token"]


async def revoke(connection: GmailConnection, settings: Settings) -> bool:
    try:
        token = cipher(settings).decrypt((connection.refresh_token or connection.access_token).encode()).decode()
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post("https://oauth2.googleapis.com/revoke", data={"token": token})
        return response.status_code in {200, 400}
    except (httpx.RequestError, InvalidToken):
        return False
