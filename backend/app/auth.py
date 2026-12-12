"""Password hashing, signed email/OAuth tokens, rate limiting, and session dependencies."""

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import secrets
from time import monotonic

from fastapi import Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from passlib.context import CryptContext
from sqlalchemy.orm import Session as DbSession

from app.config import Settings, get_settings
from app.db import get_db
from app.models import Session as AuthSession, User, utc_now

_pwd_context = CryptContext(schemes=["bcrypt"], bcrypt__rounds=12)
_DUMMY_PASSWORD_HASH = _pwd_context.hash("briefready-constant-time-guard")

OAUTH_STATE_COOKIE = "briefready_oauth_state"
_EMAIL_VERIFY_SALT = "briefready-email-verify-v1"
_PASSWORD_RESET_SALT = "briefready-password-reset-v1"
_OAUTH_STATE_SALT = "briefready-google-oauth-state-v1"

_rate_buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def hash_password(password: str) -> str:
    return _pwd_context.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        _pwd_context.verify(password, _DUMMY_PASSWORD_HASH)
        return False
    return _pwd_context.verify(password, password_hash)


def verify_dummy_password(password: str) -> None:
    _pwd_context.verify(password, _DUMMY_PASSWORD_HASH)


def require_auth_configured(settings: Settings = Depends(get_settings)) -> Settings:
    if not settings.auth_token_secret:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured (AUTH_TOKEN_SECRET is missing)",
        )
    return settings


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def user_version_stamp(user: User) -> int:
    return int(_as_utc(user.updated_at).timestamp())


def sign_email_verification_token(user_id: str, email: str, secret: str) -> str:
    serializer = URLSafeTimedSerializer(secret_key=secret, salt=_EMAIL_VERIFY_SALT)
    return serializer.dumps({"uid": user_id, "email": email})


def verify_email_verification_token(token: str, secret: str, max_age_hours: int) -> tuple[str, str]:
    serializer = URLSafeTimedSerializer(secret_key=secret, salt=_EMAIL_VERIFY_SALT)
    try:
        data = serializer.loads(token, max_age=max_age_hours * 3600)
    except (SignatureExpired, BadSignature) as exc:
        raise HTTPException(status_code=400, detail="Invalid or expired verification token") from exc
    uid = data.get("uid") if isinstance(data, dict) else None
    email = data.get("email") if isinstance(data, dict) else None
    if not isinstance(uid, str) or not isinstance(email, str):
        raise HTTPException(status_code=400, detail="Invalid verification token")
    return uid, email


def sign_password_reset_token(user: User, secret: str) -> str:
    serializer = URLSafeTimedSerializer(secret_key=secret, salt=_PASSWORD_RESET_SALT)
    return serializer.dumps({"uid": user.id, "ts": user_version_stamp(user)})


def verify_password_reset_token(token: str, secret: str, max_age_hours: int) -> tuple[str, int]:
    serializer = URLSafeTimedSerializer(secret_key=secret, salt=_PASSWORD_RESET_SALT)
    try:
        data = serializer.loads(token, max_age=max_age_hours * 3600)
    except (SignatureExpired, BadSignature) as exc:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token") from exc
    uid = data.get("uid") if isinstance(data, dict) else None
    ts = data.get("ts") if isinstance(data, dict) else None
    if not isinstance(uid, str) or not isinstance(ts, int):
        raise HTTPException(status_code=400, detail="Invalid password reset token")
    return uid, ts


def sign_oauth_state(state: str, secret: str) -> str:
    serializer = URLSafeTimedSerializer(secret_key=secret, salt=_OAUTH_STATE_SALT)
    return serializer.dumps({"state": state})


def verify_oauth_state(signed_value: str, secret: str, max_age_seconds: int = 600) -> str:
    serializer = URLSafeTimedSerializer(secret_key=secret, salt=_OAUTH_STATE_SALT)
    try:
        data = serializer.loads(signed_value, max_age=max_age_seconds)
    except (SignatureExpired, BadSignature) as exc:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state") from exc
    state = data.get("state") if isinstance(data, dict) else None
    if not isinstance(state, str) or not state:
        raise HTTPException(status_code=400, detail="Invalid OAuth state")
    return state


def check_rate_limit(
    request: Request,
    bucket: str = "auth",
    limit: int = 10,
    window_seconds: int = 600,
) -> None:
    ip = (request.client.host if request.client else "unknown") or "unknown"
    now = monotonic()
    cutoff = now - window_seconds
    timestamps = _rate_buckets[(bucket, ip)]
    while timestamps and timestamps[0] <= cutoff:
        timestamps.popleft()
    if len(timestamps) >= limit:
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Please wait a few minutes and try again.",
        )
    timestamps.append(now)


def reset_rate_limits() -> None:
    _rate_buckets.clear()


def create_session(
    db: DbSession,
    user_id: str,
    request: Request,
    settings: Settings | None = None,
) -> AuthSession:
    cfg = settings or get_settings()
    now = utc_now()
    user_agent = (request.headers.get("user-agent") or "").strip()[:500] or None
    ip = ((request.client.host if request.client else "") or "").strip()[:64] or None
    session = AuthSession(
        id=secrets.token_urlsafe(32),
        user_id=user_id,
        created_at=now,
        expires_at=now + timedelta(days=cfg.session_lifetime_days),
        last_seen_at=now,
        user_agent=user_agent,
        ip=ip,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def set_session_cookie(response: Response, session_id: str, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    response.set_cookie(
        key=cfg.session_cookie_name,
        value=session_id,
        max_age=cfg.session_lifetime_days * 86400,
        httponly=True,
        samesite="lax",
        secure=cfg.session_cookie_secure,
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    response.delete_cookie(
        key=cfg.session_cookie_name,
        httponly=True,
        samesite="lax",
        secure=cfg.session_cookie_secure,
        path="/",
    )


def current_user_optional(
    request: Request,
    db: DbSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User | None:
    cfg = settings if isinstance(settings, Settings) else get_settings()
    session_id = request.cookies.get(cfg.session_cookie_name)
    if not session_id:
        return None
    session = db.get(AuthSession, session_id)
    if session is None:
        return None
    now = utc_now()
    if _as_utc(session.expires_at) <= now:
        db.delete(session)
        db.commit()
        return None
    user = db.get(User, session.user_id)
    if user is None:
        db.delete(session)
        db.commit()
        return None
    session.last_seen_at = now
    db.commit()
    return user


def current_user_required(user: User | None = Depends(current_user_optional)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user
