"""Password hashing, rate limiting, and session dependencies."""

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import secrets
from time import monotonic

from fastapi import Depends, HTTPException, Request, Response
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.config import Settings, get_settings
from app.db import get_db
from app.models import DemoSession, Session as AuthSession, User, utc_now

_pwd_context = CryptContext(schemes=["bcrypt"], bcrypt__rounds=12)
_DUMMY_PASSWORD_HASH = _pwd_context.hash("briefready-constant-time-guard")

# Write last_seen_at at most once per this many seconds per session.
_LAST_SEEN_DEBOUNCE_SECONDS = 60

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


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def check_rate_limit(
    request: Request,
    bucket: str = "auth",
    limit: int = 10,
    window_seconds: int = 600,
) -> None:
    ip = (request.client.host if request.client else "unknown") or "unknown"
    now = monotonic()
    cutoff = now - window_seconds
    key = (bucket, ip)
    timestamps = _rate_buckets[key]
    while timestamps and timestamps[0] <= cutoff:
        timestamps.popleft()
    if not timestamps:
        # Drop the empty deque so idle keys do not accumulate forever.
        _rate_buckets.pop(key, None)
        timestamps = _rate_buckets[key]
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
    *,
    expires_at: datetime | None = None,
) -> AuthSession:
    cfg = settings or get_settings()
    now = utc_now()
    user_agent = (request.headers.get("user-agent") or "").strip()[:500] or None
    ip = ((request.client.host if request.client else "") or "").strip()[:64] or None
    session = AuthSession(
        id=secrets.token_urlsafe(32),
        user_id=user_id,
        created_at=now,
        expires_at=expires_at or (now + timedelta(days=cfg.session_lifetime_days)),
        last_seen_at=now,
        user_agent=user_agent,
        ip=ip,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def set_session_cookie(
    response: Response,
    session_id: str,
    settings: Settings | None = None,
    *,
    max_age_seconds: int | None = None,
) -> None:
    cfg = settings or get_settings()
    response.set_cookie(
        key=cfg.session_cookie_name,
        value=session_id,
        max_age=max_age_seconds if max_age_seconds is not None else cfg.session_lifetime_days * 86400,
        httponly=True,
        samesite="none" if cfg.session_cookie_secure else "lax",
        secure=cfg.session_cookie_secure,
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    response.delete_cookie(
        key=cfg.session_cookie_name,
        httponly=True,
        samesite="none" if cfg.session_cookie_secure else "lax",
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
    demo_session = None
    if getattr(user, "is_demo", False):
        demo_session = db.scalar(select(DemoSession).where(DemoSession.user_id == user.id))
        if demo_session is None or _as_utc(demo_session.expires_at) <= now:
            db.delete(session)
            db.commit()
            return None
    if (now - _as_utc(session.last_seen_at)).total_seconds() >= _LAST_SEEN_DEBOUNCE_SECONDS:
        session.last_seen_at = now
        if demo_session is not None:
            new_expiry = now + timedelta(hours=cfg.demo_session_ttl_hours)
            demo_session.expires_at = new_expiry
            session.expires_at = new_expiry
        db.commit()
    return user


def current_user_required(user: User | None = Depends(current_user_optional)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user
