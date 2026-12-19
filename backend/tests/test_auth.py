"""Offline authentication, session, rate-limit, isolation, and guest-migration tests."""

from collections.abc import Iterator
from datetime import timedelta
import importlib.util
import json
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import reset_rate_limits
from app.config import Settings, get_settings
from app.db import Base, get_db
from app.main import app
from app.models import Project, Session as AuthSession, User, utc_now

FIXTURE = Path(__file__).resolve().parents[2] / "shared" / "fixtures" / "analysis-website.json"


@pytest.fixture
def auth_env():
    reset_rate_limits()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    settings = Settings()

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as client:
            yield client, engine, settings
    finally:
        reset_rate_limits()
        app.dependency_overrides.clear()
        engine.dispose()


def _signup(
    client: TestClient,
    email: str,
    password: str = "correct-horse-99",
    display_name: str | None = None,
) -> dict:
    res = client.post(
        "/auth/signup",
        json={"email": email, "password": password, "display_name": display_name},
    )
    assert res.status_code == 201, res.text
    return res.json()["user"]


def test_health_works_without_any_auth_config() -> None:
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200


def test_release_acknowledgement_persists_and_isolates_accounts(auth_env) -> None:
    client, engine, _ = auth_env
    release = "briefready-update-2026-12-v1"
    assert client.post("/auth/release-acknowledgement", json={"release_id": release}).status_code == 401
    first = _signup(client, "release-first@example.com")
    assert first["last_seen_release"] is None
    for _ in range(2):
        assert client.post("/auth/release-acknowledgement", json={"release_id": release}).status_code == 204
    assert client.get("/auth/me").json()["user"]["last_seen_release"] == release
    client.post("/auth/logout")
    second = _signup(client, "release-second@example.com")
    assert second["last_seen_release"] is None
    client.post("/auth/logout")
    login = client.post("/auth/login", json={"email": first["email"], "password": "correct-horse-99"})
    assert login.json()["user"]["last_seen_release"] == release
    next_release = "briefready-update-2027-01-v1"
    assert client.post("/auth/release-acknowledgement", json={"release_id": next_release}).status_code == 204
    with Session(engine) as db:
        assert db.get(User, first["id"]).last_seen_release == next_release
        assert db.get(User, second["id"]).last_seen_release is None


def test_release_acknowledgement_validates_identifiers(auth_env) -> None:
    client, _, _ = auth_env
    _signup(client, "release-validation@example.com")
    for release_id in ("", "x" * 121, "invalid release", "../release"):
        assert client.post("/auth/release-acknowledgement", json={"release_id": release_id}).status_code == 422
    assert client.get("/auth/me").json()["user"]["last_seen_release"] is None


def test_release_migration_upgrade_and_downgrade() -> None:
    migration_path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0016_user_release_acknowledgement.py"
    spec = importlib.util.spec_from_file_location("release_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE users (id VARCHAR(36) PRIMARY KEY)")
        connection.exec_driver_sql("INSERT INTO users (id) VALUES ('existing-account')")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            assert connection.exec_driver_sql("SELECT last_seen_release FROM users").scalar() is None
            migration.downgrade()
            assert [column["name"] for column in inspect(connection).get_columns("users")] == ["id"]
    engine.dispose()


def test_signup_opens_session_and_me_returns_user(auth_env) -> None:
    client, engine, settings = auth_env
    res = client.post(
        "/auth/signup",
        json={"email": "Ada@Example.com", "password": "password123", "display_name": "Ada Lovelace"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["display_name"] == "Ada Lovelace"
    assert client.cookies.get(settings.session_cookie_name)

    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "ada@example.com"

    with Session(engine) as db:
        stored = db.scalar(select(User).where(User.email == "ada@example.com"))
        assert stored is not None
        assert stored.password_hash.startswith("$2b$12$")


def test_duplicate_email_returns_409(auth_env) -> None:
    client, _, _ = auth_env
    _signup(client, "dup@example.com")
    client.post("/auth/logout")
    again = client.post(
        "/auth/signup",
        json={"email": "dup@example.com", "password": "another-pass-1"},
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "conflict"


def test_login_wrong_password_and_unknown_email_return_generic_401(auth_env) -> None:
    client, _, _ = auth_env
    _signup(client, "known@example.com", "correct-password")
    client.post("/auth/logout")

    wrong_pw = client.post("/auth/login", json={"email": "known@example.com", "password": "wrong-password"})
    unknown = client.post("/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"})

    assert wrong_pw.status_code == 401
    assert unknown.status_code == 401
    assert wrong_pw.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert "not found" not in unknown.json()["error"]["message"].lower()


def test_login_round_trip_after_signup(auth_env) -> None:
    client, _, settings = auth_env
    _signup(client, "login@example.com", "password123")
    client.post("/auth/logout")
    assert settings.session_cookie_name not in client.cookies
    assert client.get("/auth/me").status_code == 401

    res = client.post("/auth/login", json={"email": "login@example.com", "password": "password123"})
    assert "samesite=lax" in res.headers["set-cookie"].lower()
    assert "secure" not in res.headers["set-cookie"].lower()
    assert res.status_code == 200
    assert client.get("/auth/me").status_code == 200


def test_logout_clears_cookie_and_invalidates_session(auth_env) -> None:
    client, engine, settings = auth_env
    _signup(client, "bye@example.com")
    assert client.cookies.get(settings.session_cookie_name)
    assert client.post("/auth/logout").status_code == 204
    assert client.cookies.get(settings.session_cookie_name) in (None, "")
    with Session(engine) as db:
        assert db.scalars(select(AuthSession)).all() == []
    assert client.get("/auth/me").status_code == 401


def test_expired_session_returns_401(auth_env) -> None:
    client, engine, settings = auth_env
    _signup(client, "expired@example.com")
    sid = client.cookies.get(settings.session_cookie_name)
    with Session(engine) as db:
        session = db.get(AuthSession, sid)
        assert session is not None
        session.expires_at = utc_now() - timedelta(seconds=1)
        db.commit()
    assert client.get("/auth/me").status_code == 401


def test_cross_user_project_access_returns_404(auth_env) -> None:
    _, _, _ = auth_env

    with TestClient(app) as client_b:
        _signup(client_b, "userb@example.com")
        proj_b = client_b.post("/api/v1/projects", json={"name": "User B secret project"}).json()
        chat_b = client_b.post(f"/api/v1/projects/{proj_b['id']}/chats", json={"title": "Private chat"}).json()

    with TestClient(app) as client_a:
        _signup(client_a, "usera@example.com")
        assert client_a.get("/api/v1/projects").json() == []
        assert client_a.get(f"/api/v1/projects/{proj_b['id']}").status_code == 404
        assert client_a.get(f"/api/v1/projects/{proj_b['id']}/chats/{chat_b['id']}").status_code == 404


def test_guest_migration_replays_snapshot_and_is_idempotent(auth_env) -> None:
    client, _, _ = auth_env
    _signup(client, "migrator@example.com")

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

    replay = client.post("/auth/migrate-guest", json=snapshot)
    assert replay.status_code == 200
    assert replay.json() == first_map
    assert len(client.get("/api/v1/projects").json()) == 1

    ctx = client.get(f"/api/v1/projects/{server_proj}/context").json()
    assert ctx["shared_context"] == "Client prefers warm bakery tones."
    versions = client.get(
        f"/api/v1/projects/{server_proj}/chats/{server_chat}/analyses/{server_run}/brief-versions"
    ).json()
    assert [v["version"] for v in versions] == [2, 1]


def test_guest_migration_preserves_standalone_chat(auth_env) -> None:
    client, _, _ = auth_env
    _signup(client, "standalone-migrator@example.com")
    sample_analysis = json.loads(FIXTURE.read_text(encoding="utf-8-sig"))
    snapshot = {
        "version": 1,
        "migration_token": "mig-standalone-123",
        "projects": [],
        "chats": {"standalone": [{"id": "local-chat", "project_id": None, "title": "Independent request"}]},
        "analyses": {"local-chat": [{"id": "local-run", "chat_id": "local-chat", "response": sample_analysis}]},
        "briefs": {},
    }
    response = client.post("/auth/migrate-guest", json=snapshot)
    assert response.status_code == 200, response.text
    ids = response.json()
    assert ids["projects"] == {}
    assert client.get("/api/v1/projects").json() == []
    chats = client.get("/api/v1/chats").json()
    assert len(chats) == 1 and chats[0]["project_id"] is None
    assert chats[0]["id"] == ids["chats"]["local-chat"]
    assert client.get(f"/api/v1/projects/standalone/chats/{chats[0]['id']}/analyses/{ids['analyses']['local-run']}").status_code == 200


def test_rate_limit_blocks_excessive_login_attempts(auth_env) -> None:
    client, _, _ = auth_env
    for _ in range(10):
        res = client.post("/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"})
        assert res.status_code == 401
    blocked = client.post("/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"


def test_0005_drop_oauth_migration_round_trip() -> None:
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE users ("
                "id VARCHAR(36) PRIMARY KEY, "
                "email VARCHAR(320) NOT NULL, "
                "password_hash VARCHAR(128), "
                "display_name VARCHAR(120), "
                "email_verified_at DATETIME, "
                "created_at DATETIME NOT NULL, "
                "updated_at DATETIME NOT NULL)"
            )
            conn.exec_driver_sql(
                "CREATE TABLE oauth_identities ("
                "id VARCHAR(36) PRIMARY KEY, "
                "user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
                "provider VARCHAR(32) NOT NULL, "
                "subject VARCHAR(255) NOT NULL, "
                "email VARCHAR(320), "
                "created_at DATETIME NOT NULL)"
            )
            conn.exec_driver_sql(
                "CREATE INDEX ix_oauth_identities_user_id ON oauth_identities (user_id)"
            )

        path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0005_drop_oauth.py"
        spec = importlib.util.spec_from_file_location("drop_oauth_migration", path)
        assert spec is not None and spec.loader is not None
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)

        with engine.begin() as conn:
            migration.op = Operations(MigrationContext.configure(conn))
            migration.upgrade()
            inspector = inspect(conn)
            assert "oauth_identities" not in inspector.get_table_names()
            assert "email_verified_at" not in {c["name"] for c in inspector.get_columns("users")}

        with engine.begin() as conn:
            migration.op = Operations(MigrationContext.configure(conn))
            migration.downgrade()
            inspector = inspect(conn)
            assert "oauth_identities" in inspector.get_table_names()
            assert "email_verified_at" in {c["name"] for c in inspector.get_columns("users")}
    finally:
        engine.dispose()
