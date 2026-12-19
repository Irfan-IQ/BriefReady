"""Isolated demo session creation, expiry checks, and safe bounded cleanup."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import secrets

from sqlalchemy import exists, select
from sqlalchemy.orm import Session as DbSession

from app.auth import hash_password
from app.config import Settings, get_settings
from app.demo.seed import seed_demo_workspace
from app.models import DemoSession, Session as AuthSession, User, utc_now

logger = logging.getLogger("briefready.demo")


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def cleanup_expired_demo_sessions(
    db: DbSession,
    *,
    limit: int = 25,
    now: datetime | None = None,
) -> int:
    """Safely delete up to `limit` expired demo identities with no active auth sessions.

    Never deletes normal registered users (`is_demo == False`).
    Relies on foreign-key `ON DELETE CASCADE` to clean up projects, chats, analyses,
    brief versions, project versions, and demo_sessions rows.
    """
    current = now or utc_now()
    active_session_exists = exists(
        select(AuthSession.id).where(
            AuthSession.user_id == User.id,
            AuthSession.expires_at > current,
        )
    )
    stale_users = list(
        db.scalars(
            select(User)
            .join(DemoSession, DemoSession.user_id == User.id)
            .where(
                User.is_demo.is_(True),
                DemoSession.expires_at <= current,
                ~active_session_exists,
            )
            .order_by(DemoSession.expires_at.asc())
            .limit(max(1, limit))
        )
    )
    deleted = 0
    for user in stale_users:
        db.delete(user)
        deleted += 1
    if deleted:
        db.flush()
    return deleted


def create_demo_identity(
    db: DbSession,
    settings: Settings | None = None,
) -> tuple[User, DemoSession]:
    """Create a unique isolated demo user, DemoSession, and seeded Pulse workspace."""
    cfg = settings or get_settings()
    now = utc_now()

    # Safe bounded opportunistic cleanup (does not require a background scheduler)
    try:
        removed = cleanup_expired_demo_sessions(db, limit=cfg.demo_cleanup_batch_size, now=now)
        if removed:
            logger.info("Cleaned up %d expired demo session(s)", removed)
    except Exception:
        logger.warning("Opportunistic demo cleanup skipped due to error", exc_info=True)

    demo_token = secrets.token_urlsafe(32)
    unique_email = f"demo+{secrets.token_hex(12)}@demo.briefready.local"
    random_secret = secrets.token_urlsafe(32)

    user = User(
        email=unique_email,
        password_hash=hash_password(random_secret),
        display_name="Demo user",
        is_demo=True,
    )
    db.add(user)
    db.flush()

    demo_session = DemoSession(
        id=demo_token,
        user_id=user.id,
        created_at=now,
        expires_at=now + timedelta(hours=cfg.demo_session_ttl_hours),
    )
    db.add(demo_session)
    db.flush()

    if cfg.demo_seed_project_enabled:
        seed_demo_workspace(db, user)

    return user, demo_session


def get_valid_demo_session(db: DbSession, user_id: str, *, now: datetime | None = None) -> DemoSession | None:
    current = now or utc_now()
    row = db.scalar(select(DemoSession).where(DemoSession.user_id == user_id))
    if row is None or _as_utc(row.expires_at) <= current:
        return None
    return row
