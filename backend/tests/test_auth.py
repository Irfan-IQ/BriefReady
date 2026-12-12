"""Offline authentication, session, Google OAuth, rate limit, isolation, and guest migration tests."""

from collections.abc import Iterator
import importlib.util
import json
import logging
from pathlib import Path
import re
from urllib.parse import parse_qs, urlparse

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import email as email_service
from app.auth import reset_rate_limits
from app.config import Settings, get_settings
from app.db import Base, get_db
from app.main import app
from app.models import OAuthIdentity, Project, Session as AuthSession, User
from app.routes import auth as auth_routes

FIXTURE = Path(__file__).resolve().parents[2] / "shared" / "fixtures" / "analysis-website.json"


def _extract_token(body: str) -> str:
    match = re.search(r"[?&]token=([^\s]+)", body)
    assert match is not None, f"Expected token URL in email body, got: {body}"
    return match.group(1)


@pytest.fixture
def auth_env(monkeypatch):
    reset_rate_limits()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    settings = Settings(
        auth_token_secret="test-auth-token-secret-key-2026",
        frontend_url="http://localhost:5173",
        google_oauth_client_id="google-test-client-id",
        google_oauth_client_secret="google-test-client-secret",
        google_oauth_redirect_uri="http://localhost:8000/auth/google/callback",
    )
    sent_emails: list[dict[str, str]] = []

    def fake_send_email(to: str, subject: str, body: str) -> None:
        sent_emails.append({"to": to, "subject": subject, "body": body})

    monkeypatch.setattr(email_service, "send_email", fake_send_email)

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as client:
            yield client, engine, settings, sent_emails
    finally:
        reset_rate_limits()
        app.dependency_overrides.clear()
        engine.dispose()


def _signup_and_verify(
    client: TestClient,
    sent_emails: list[dict[str, str]],
    email: str,
    password: str = "correct-horse-99",
    display_name: str | None = None,
) -> dict:
    res = client.post(
        "/auth/signup",
        json={"email": email, "password": password, "display_name": display_name},
    )
    assert res.status_code == 201, res.text
    assert res.json()["verification_required"] is True
    token = _extract_token(sent_emails[-1]["body"])
    verified = client.post("/auth/verify-email", json={"token": token})
    assert verified.status_code == 200, verified.text
    return verified.json()["user"]


def test_auth_token_secret_unset_returns_503_while_health_works() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(auth_token_secret=None)
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/health").status_code == 200
            signup = client.post(
                "/auth/signup",
                json={"email": "user@example.com", "password": "password123"},
            )
            assert signup.status_code == 503
            assert signup.json()["error"]["code"] == "service_unavailable"
            assert "AUTH_TOKEN_SECRET" in signup.json()["error"]["message"]
    finally:
        app.dependency_overrides.clear()


def test_signup_unverified_cannot_login_then_verify_login_and_me(auth_env) -> None:
    client, engine, settings, sent_emails = auth_env
    signup = client.post(
        "/auth/signup",
        json={"email": "Ada@Example.com", "password": "password123", "display_name": "Ada Lovelace"},
    )
    assert signup.status_code == 201
    assert signup.json()["verification_required"] is True
    assert settings.session_cookie_name not in client.cookies
    assert client.get("/auth/me").status_code == 401

    # Unverified account cannot log in.
    refused = client.post("/auth/login", json={"email": "ada@example.com", "password": "password123"})
    assert refused.status_code == 403
    assert client.get("/auth/me").status_code == 401

    # Verify email -> sets session cookie -> /auth/me returns user.
    assert len(sent_emails) == 1
    token = _extract_token(sent_emails[0]["body"])
    verified = client.post("/auth/verify-email", json={"token": token})
    assert verified.status_code == 200
    assert verified.json()["user"]["email"] == "ada@example.com"
    assert verified.json()["user"]["display_name"] == "Ada Lovelace"
    assert client.cookies.get(settings.session_cookie_name)

    # Logout revokes DB session, then standard login succeeds and /auth/me returns user.
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401
    with Session(engine) as db:
        assert db.scalars(select(AuthSession)).all() == []
        stored_user = db.scalar(select(User).where(User.email == "ada@example.com"))
        assert stored_user is not None
        assert stored_user.password_hash is not None
        assert stored_user.password_hash.startswith("$2b$12$")

    logged_in = client.post("/auth/login", json={"email": "ada@example.com", "password": "password123"})
    assert logged_in.status_code == 200
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json() == {
        "user": {
            "id": signup.json()["user_id"],
            "email": "ada@example.com",
            "display_name": "Ada Lovelace",
        }
    }


def test_wrong_password_and_unknown_email_return_generic_401(auth_env) -> None:
    client, _, _, sent_emails = auth_env
    _signup_and_verify(client, sent_emails, "known@example.com", "correct-password")
    client.post("/auth/logout")

    wrong_pw = client.post("/auth/login", json={"email": "known@example.com", "password": "wrong-password"})
    unknown = client.post("/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"})

    assert wrong_pw.status_code == 401
    assert unknown.status_code == 401
    assert wrong_pw.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert "not found" not in unknown.json()["error"]["message"].lower()


def test_password_reset_does_not_leak_unknown_email_and_rotates_password(auth_env) -> None:
    client, engine, settings, sent_emails = auth_env

    # Unknown email returns 204 and sends no email.
    unknown_res = client.post("/auth/password-reset/request", json={"email": "ghost@example.com"})
    assert unknown_res.status_code == 204
    assert sent_emails == []

    # Known user with an active session in another client gets session revoked on password reset.
    user = _signup_and_verify(client, sent_emails, "resetme@example.com", "initial-pass-1")
    with TestClient(app) as second_device:
        assert second_device.post(
            "/auth/login",
            json={"email": "resetme@example.com", "password": "initial-pass-1"},
        ).status_code == 200
        assert second_device.get("/auth/me").status_code == 200

        sent_emails.clear()
        req_res = client.post("/auth/password-reset/request", json={"email": "resetme@example.com"})
        assert req_res.status_code == 204
        assert len(sent_emails) == 1
        reset_token = _extract_token(sent_emails[0]["body"])

        # Reset from an unauthenticated browser revokes all existing sessions.
        with TestClient(app) as unauthed:
            confirm = unauthed.post(
                "/auth/password-reset/confirm",
                json={"token": reset_token, "new_password": "rotated-pass-2"},
            )
            assert confirm.status_code == 204
            # Reusing the same reset token fails once password rotated.
            reuse = unauthed.post(
                "/auth/password-reset/confirm",
                json={"token": reset_token, "new_password": "rotated-pass-3"},
            )
            assert reuse.status_code == 400

        # Previous session on second_device is revoked.
        assert second_device.get("/auth/me").status_code == 401
        with Session(engine) as db:
            assert db.scalars(select(AuthSession).where(AuthSession.user_id == user["id"])).all() == []

    # Old password fails; new password works.
    client.cookies.delete(settings.session_cookie_name)
    assert client.post("/auth/login", json={"email": "resetme@example.com", "password": "initial-pass-1"}).status_code == 401
    assert client.post("/auth/login", json={"email": "resetme@example.com", "password": "rotated-pass-2"}).status_code == 200


def test_cross_user_project_access_returns_404_not_403(auth_env) -> None:
    _, _, _, sent_emails = auth_env

    with TestClient(app) as client_b:
        _signup_and_verify(client_b, sent_emails, "userb@example.com")
        proj_b = client_b.post("/api/v1/projects", json={"name": "User B secret project"}).json()
        chat_b = client_b.post(f"/api/v1/projects/{proj_b['id']}/chats", json={"title": "Private chat"}).json()

    with TestClient(app) as client_a:
        _signup_and_verify(client_a, sent_emails, "usera@example.com")
        assert client_a.get("/api/v1/projects").json() == []
        assert client_a.get(f"/api/v1/projects/{proj_b['id']}").status_code == 404
        assert client_a.patch(f"/api/v1/projects/{proj_b['id']}", json={"name": "Hijack"}).status_code == 404
        assert client_a.delete(f"/api/v1/projects/{proj_b['id']}").status_code == 404
        assert client_a.get(f"/api/v1/projects/{proj_b['id']}/context").status_code == 404
        assert client_a.get(f"/api/v1/projects/{proj_b['id']}/knowledge").status_code == 404
        assert client_a.get(f"/api/v1/projects/{proj_b['id']}/chats").status_code == 404
        assert client_a.get(f"/api/v1/projects/{proj_b['id']}/chats/{chat_b['id']}").status_code == 404
        assert client_a.get(f"/api/v1/projects/{proj_b['id']}/chats/{chat_b['id']}/messages").status_code == 404


def test_guest_migration_replays_snapshot_and_is_idempotent(auth_env) -> None:
    client, _, _, sent_emails = auth_env
    _signup_and_verify(client, sent_emails, "migrator@example.com")

    sample_analysis = json.loads(FIXTURE.read_text(encoding="utf-8-sig"))
    snapshot = {
        "version": 1,
        "migration_token": "mig-token-abc-123",
        "projects": [
            {
                "id": "local-proj-1",
                "name": "Guest bakery",
                "description": "Started locally",
                "created_at": "2026-12-12T10:00:00Z",
                "updated_at": "2026-12-12T10:05:00Z",
            }
        ],
        "chats": {
            "local-proj-1": [
                {
                    "id": "local-chat-1",
                    "project_id": "local-proj-1",
                    "title": "Initial email",
                    "created_at": "2026-12-12T10:01:00Z",
                    "updated_at": "2026-12-12T10:05:00Z",
                }
            ]
        },
        "analyses": {
            "local-chat-1": [
                {
                    "id": "local-run-1",
                    "chat_id": "local-chat-1",
                    "source_message_id": "local-msg-1",
                    "created_at": "2026-12-12T10:02:00Z",
                    "response": sample_analysis,
                }
            ]
        },
        "briefs": {
            "local-run-1": [
                {
                    "id": "local-brief-1",
                    "analysis_run_id": "local-run-1",
                    "version": 1,
                    "content": sample_analysis["brief_markdown"],
                    "created_at": "2026-12-12T10:02:00Z",
                },
                {
                    "id": "local-brief-2",
                    "analysis_run_id": "local-run-1",
                    "version": 2,
                    "content": sample_analysis["brief_markdown"] + "\nConfirmed palette.\n",
                    "created_at": "2026-12-12T10:04:00Z",
                },
            ]
        },
        "knowledge": {},
        "shared_context": {"local-proj-1": "Client prefers warm bakery tones."},
    }

    first = client.post("/auth/migrate-guest", json=snapshot)
    assert first.status_code == 200, first.text
    first_map = first.json()
    server_proj = first_map["projects"]["local-proj-1"]
    server_chat = first_map["chats"]["local-chat-1"]
    server_run = first_map["analyses"]["local-run-1"]
    assert server_proj != "local-proj-1"
    assert len(first_map["briefs"]) == 2
    assert first_map["knowledge"]["local-proj-1"] == server_proj

    # Replaying the exact same migration_token is an idempotent no-op.
    replay = client.post("/auth/migrate-guest", json=snapshot)
    assert replay.status_code == 200
    assert replay.json() == first_map
    assert len(client.get("/api/v1/projects").json()) == 1

    # Verify migrated hierarchy & brief history are queryable under the signed-in user.
    ctx = client.get(f"/api/v1/projects/{server_proj}/context").json()
    assert ctx["shared_context"] == "Client prefers warm bakery tones."
    versions = client.get(
        f"/api/v1/projects/{server_proj}/chats/{server_chat}/analyses/{server_run}/brief-versions"
    ).json()
    assert [v["version"] for v in versions] == [2, 1]


def test_google_oauth_start_and_callback_flow(auth_env, monkeypatch) -> None:
    client, engine, _, _ = auth_env

    async def fake_exchange(code: str, settings: Settings):
        assert code == "stub-google-code"
        return {
            "sub": "google-subject-42",
            "email": "Grace@Example.com",
            "email_verified": True,
            "name": "Grace Hopper",
        }

    monkeypatch.setattr(auth_routes, "exchange_google_code", fake_exchange)

    start = client.get("/auth/google/start", follow_redirects=False)
    assert start.status_code == 302
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]

    # Tampered state is rejected.
    bad = client.get("/auth/google/callback", params={"state": "tampered", "code": "stub-google-code"})
    assert bad.status_code == 400

    callback = client.get(
        "/auth/google/callback",
        params={"state": state, "code": "stub-google-code"},
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert callback.headers["location"] == "http://localhost:5173/app"

    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "grace@example.com"
    assert me.json()["user"]["display_name"] == "Grace Hopper"

    with Session(engine) as db:
        identity = db.scalar(select(OAuthIdentity).where(OAuthIdentity.provider == "google"))
        assert identity is not None and identity.subject == "google-subject-42"


def test_rate_limit_blocks_excessive_login_attempts(auth_env) -> None:
    client, _, _, _ = auth_env
    for _ in range(10):
        res = client.post("/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"})
        assert res.status_code == 401
    blocked = client.post("/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"


def test_dev_email_logs_link_when_smtp_not_configured(caplog) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(smtp_host=None)
    try:
        with caplog.at_level(logging.INFO, logger="briefready.email"):
            email_service.send_email("dev@example.com", "Verify", "http://localhost:5173/verify?token=xyz")
        assert any("[DEV EMAIL]" in rec.getMessage() and "token=xyz" in rec.getMessage() for rec in caplog.records)
    finally:
        app.dependency_overrides.clear()


def test_0004_auth_migration_upgrades_and_downgrades_without_touching_gmail() -> None:
    engine = create_engine("sqlite:///:memory:")
    auth_tables = {"users", "oauth_identities", "sessions", "guest_migrations"}
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE projects ("
            "id VARCHAR(36) PRIMARY KEY, "
            "name VARCHAR(120) NOT NULL, "
            "description TEXT NOT NULL, "
            "shared_context TEXT NOT NULL, "
            "created_at DATETIME NOT NULL, "
            "updated_at DATETIME NOT NULL)"
        )
        for table in Base.metadata.tables.values():
            if table.name not in auth_tables and table.name != "projects":
                table.create(conn)

    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0004_auth.py"
    spec = importlib.util.spec_from_file_location("auth_migration", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    try:
        with engine.begin() as conn:
            migration.op = Operations(MigrationContext.configure(conn))
            migration.upgrade()
            inspector = inspect(conn)
            assert auth_tables <= set(inspector.get_table_names())
            assert "gmail_connections" in inspector.get_table_names()
            assert "user_id" in {col["name"] for col in inspector.get_columns("projects")}

        with engine.begin() as conn:
            migration.op = Operations(MigrationContext.configure(conn))
            migration.downgrade()
            inspector = inspect(conn)
            assert not (auth_tables & set(inspector.get_table_names()))
            assert "gmail_connections" in inspector.get_table_names()
            assert "user_id" not in {col["name"] for col in inspector.get_columns("projects")}
    finally:
        engine.dispose()
