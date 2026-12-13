"""Offline Gmail connector contract and isolation tests."""

import base64
from collections.abc import Iterator
from datetime import timedelta
from email import message_from_bytes
import secrets
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.db import Base, get_db
from app.dependencies import get_analysis_provider
from app.analysis.gemini_provider import MockGeminiProvider
from app.integrations.gmail import client as gmail_client
from app.integrations.gmail import oauth
from app.integrations.gmail.normalizer import analysis_text, html_to_text, normalize_message, normalize_thread
from app.main import app
from app.models import GmailConnection, GmailImport, Message, Session as AuthSession, User, utc_now
from app import models as _models  # noqa: F401


def _auth_cookie(client: TestClient, engine, cookie_name: str, email: str) -> None:
    now = utc_now()
    sid = secrets.token_urlsafe(32)
    with Session(engine) as db:
        user = User(email=email, password_hash="$2b$12$abcdefghijklmnopqrstuvabcdefghijklmnopqrstuvabcdefghij")
        db.add(user)
        db.flush()
        db.add(AuthSession(id=sid, user_id=user.id, created_at=now, expires_at=now + timedelta(days=30), last_seen_at=now))
        db.commit()
    client.cookies.set(cookie_name, sid)


def gmail_payload(message_id="m1", text="Please build a website with 4 pages and a $2,000 budget."):
    return {"id": message_id, "threadId": "t1", "internalDate": "1700000000000", "snippet": "Please build a website",
            "labelIds": ["INBOX", "UNREAD"], "payload": {"mimeType": "text/plain",
            "headers": [{"name": "From", "value": "Ada Client <ada@example.com>"},
                        {"name": "To", "value": "team@example.com"},
                        {"name": "Subject", "value": "Website request"},
                        {"name": "Message-ID", "value": "<rfc1@example.com>"},
                        {"name": "Reply-To", "value": "ada@example.com"}],
            "body": {"data": base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")}}}


@pytest.fixture
def gmail_env(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    key = Fernet.generate_key().decode()
    settings = Settings(gmail_enabled=True, google_client_id="test-client", google_client_secret="test-secret",
                        google_redirect_uri="http://localhost:8000/api/v1/gmail/callback",
                        gmail_token_encryption_key=key, frontend_url="http://localhost:5173")

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_settings] = lambda: settings
    real_client = httpx.AsyncClient
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        path = request.url.path
        if path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "access-secret", "refresh_token": "refresh-secret",
                                              "expires_in": 3600, "scope": " ".join(oauth.SCOPES)})
        if path.endswith("/revoke"):
            return httpx.Response(200, json={})
        if path.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "team@example.com"})
        if path.endswith("/messages"):
            return httpx.Response(200, json={"messages": [{"id": "m1", "threadId": "t1"}],
                                              "nextPageToken": "next-1", "resultSizeEstimate": 1})
        if path.endswith("/messages/m1"):
            return httpx.Response(200, json=gmail_payload())
        if path.endswith("/threads/t1"):
            return httpx.Response(200, json={"id": "t1", "messages": [gmail_payload()]})
        if path.endswith("/drafts") and request.method == "POST":
            return httpx.Response(200, json={"id": "draft1"})
        if path.endswith("/drafts/draft1") and request.method == "PUT":
            return httpx.Response(200, json={"id": "draft1"})
        return httpx.Response(404, json={"error": "not found"})

    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **kw: real_client(transport=httpx.MockTransport(handle), **kw))
    try:
        with TestClient(app) as api:
            _auth_cookie(api, engine, settings.session_cookie_name, "team@example.com")
            yield api, engine, settings, calls
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def connect(api: TestClient):
    response = api.post("/api/v1/gmail/connect")
    assert response.status_code == 200, response.text
    url = response.json()["authorization_url"]
    query = parse_qs(urlparse(url).query)
    assert query["code_challenge_method"] == ["S256"]
    assert set(query["scope"][0].split()) == set(oauth.SCOPES)
    callback = api.get("/api/v1/gmail/callback", params={"state": query["state"][0], "code": "oauth-code"}, follow_redirects=False)
    assert callback.status_code == 303, callback.text
    assert callback.headers["location"] == "http://localhost:5173/?gmail=connected"


def test_disabled_mode_and_invalid_configuration(gmail_env):
    api, _, settings, calls = gmail_env
    app.dependency_overrides[get_settings] = lambda: settings.model_copy(update={"gmail_enabled": False})
    assert api.get("/api/v1/health").status_code == 200
    response = api.get("/api/v1/gmail/messages")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "gmail_unavailable"
    app.dependency_overrides[get_settings] = lambda: settings.model_copy(update={"google_client_secret": None})
    assert api.post("/api/v1/gmail/connect").status_code == 503
    assert not calls


def test_existing_platform_routes_work_before_optional_migration():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    gmail_tables = {"gmail_connections", "gmail_oauth_states", "gmail_imports", "gmail_drafts"}
    Base.metadata.create_all(engine, tables=[table for table in Base.metadata.tables.values() if table.name not in gmail_tables])

    def legacy_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = legacy_db
    try:
        with TestClient(app) as api:
            _auth_cookie(api, engine, get_settings().session_cookie_name, "legacy@example.com")
            created = api.post("/api/v1/projects", json={"name": "Legacy project"})
            assert created.status_code == 201
            assert api.get("/api/v1/projects").json()[0]["id"] == created.json()["id"]
            assert api.get(f"/api/v1/projects/{created.json()['id']}").status_code == 200
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_oauth_state_encryption_disconnect_and_session_isolation(gmail_env):
    api, engine, _, calls = gmail_env
    assert api.get("/api/v1/gmail/status").json() == {"connected": False, "email": None, "scopes": []}
    response = api.post("/api/v1/gmail/connect")
    state = parse_qs(urlparse(response.json()["authorization_url"]).query)["state"][0]
    assert api.get("/api/v1/gmail/callback", params={"state": "wrong", "code": "code"}).status_code == 400
    assert api.get("/api/v1/gmail/callback", params={"state": state, "code": "code"}, follow_redirects=False).status_code == 303
    assert api.get("/api/v1/gmail/callback", params={"state": state, "code": "code"}).status_code == 400
    status = api.get("/api/v1/gmail/status").json()
    assert status["connected"] and status["email"] == "team@example.com"
    with Session(engine) as db:
        connection = db.scalar(select(GmailConnection))
        assert "access-secret" not in connection.access_token
        assert "refresh-secret" not in connection.refresh_token
        assert connection.session_hash != api.cookies.get(oauth.COOKIE)
    other = TestClient(app)
    assert other.get("/api/v1/gmail/messages").status_code == 401
    assert api.delete("/api/v1/gmail/disconnect").status_code == 200
    assert api.get("/api/v1/gmail/status").json()["connected"] is False
    assert any(str(call.url).endswith("/revoke") for call in calls)


def test_search_detail_thread_import_reply_and_drafts(gmail_env, brief_response):
    api, engine, _, calls = gmail_env
    app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(brief_response("Please build a website with 4 pages and a $2,000 budget."))
    connect(api)
    listing = api.get("/api/v1/gmail/messages", params={"q": "from:ada@example.com", "page_size": 1}).json()
    assert listing["next_page_token"] == "next-1"
    assert listing["messages"][0]["sender_email"] == "ada@example.com"
    assert "body_text" not in listing["messages"][0]
    assert api.get("/api/v1/gmail/messages/m1").json()["body_text"].startswith("Please build")
    assert len(api.get("/api/v1/gmail/threads/t1").json()["messages"]) == 1
    project = api.post("/api/v1/projects", json={"name": "Website"}).json()
    chat = api.post(f"/api/v1/projects/{project['id']}/chats", json={"title": "Email"}).json()
    import_body = {"project_id": project["id"], "chat_id": chat["id"], "source_type": "message", "source_id": "m1"}
    imported = api.post("/api/v1/gmail/imports", json=import_body)
    assert imported.status_code == 201, imported.text
    analysis = imported.json()["analysis"]
    assert analysis["response"]["input"]["source_id"] == "message:m1"
    assert analysis["response"]["input"]["project_type"] == "software"
    assert analysis["response"]["stack_candidates"]
    assert any(r["status"] == "confirmed" for r in analysis["response"]["requirements"])
    with Session(engine) as db:
        record = db.scalar(select(GmailImport))
        assert record.source_metadata["source_type"] == "gmail"
        assert record.source_metadata["messages"][0]["original_content"].startswith("Please build")
    with TestClient(app) as other:
        _auth_cookie(other, engine, get_settings().session_cookie_name, "other@example.com")
        assert all(item["id"] != project["id"] for item in other.get("/api/v1/projects").json())
        assert other.get(f"/api/v1/projects/{project['id']}").status_code == 404
        assert other.get(f"/api/v1/projects/{project['id']}/chats/{chat['id']}/messages").status_code == 404
        assert other.get(f"/api/v1/projects/{project['id']}/chats/{chat['id']}/analyses/{analysis['id']}").status_code == 404
        assert other.post("/api/v1/gmail/replies/preview", json={"project_id": project["id"], "chat_id": chat["id"],
                                                                "analysis_id": analysis["id"]}).status_code == 401
    repeated = api.post("/api/v1/gmail/imports", json=import_body).json()
    assert repeated["imported"] is False and repeated["analysis"]["id"] == analysis["id"]
    reanalyzed = api.post("/api/v1/gmail/imports", json={**import_body, "reanalyze": True}).json()
    assert reanalyzed["imported"] is True and reanalyzed["analysis"]["id"] != analysis["id"]
    assert len(api.get(f"/api/v1/projects/{project['id']}/chats/{chat['id']}/messages").json()) == 1
    preview = api.post("/api/v1/gmail/replies/preview", json={"project_id": project["id"], "chat_id": chat["id"],
                                                          "analysis_id": reanalyzed["analysis"]["id"]})
    assert preview.status_code == 200, preview.text
    reply = preview.json()
    assert reply["recipient"] == "ada@example.com" and reply["question_ids"]
    created = api.post("/api/v1/gmail/drafts", json={**reply, "body": reply["body"] + "\nAdditional note.",
                                                      "idempotency_key": "draft-key-1"})
    assert created.status_code == 201, created.text
    assert created.json() == {"draft_id": "draft1", "created": True}
    assert api.post("/api/v1/gmail/drafts", json={**reply, "body": reply["body"] + "\nAdditional note.",
                                                       "idempotency_key": "draft-key-1"}).json()["created"] is False
    assert api.post("/api/v1/gmail/drafts", json={**reply, "idempotency_key": "draft-key-1"}).status_code == 409
    assert api.put("/api/v1/gmail/drafts/draft1", json={**reply, "body": "Updated questions"}).status_code == 200
    assert api.post("/api/v1/gmail/drafts", json={**reply, "body": reply["body"] + "\nAdditional note.",
                                                       "idempotency_key": "draft-key-1"}).json()["created"] is False
    assert api.post("/api/v1/gmail/drafts", json={**reply, "recipient": "other@example.com",
                                                       "idempotency_key": "draft-key-2"}).status_code == 422
    draft_calls = [call for call in calls if "/drafts" in str(call.url)]
    raw = __import__("json").loads(draft_calls[0].content)["message"]["raw"]
    mime = message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    assert mime["In-Reply-To"] == "<rfc1@example.com>"
    assert mime["To"] == "ada@example.com"
    assert not any("/send" in str(call.url) for call in calls)


def test_normalization_multipart_html_and_chronology():
    html = "<script>alert('x')</script><p>Ship by Friday &amp; include 3 pages.</p><img src='https://tracker'>"
    assert html_to_text(html) == "Ship by Friday & include 3 pages."
    data = gmail_payload("m2")
    data["payload"] = {"mimeType": "multipart/alternative", "headers": data["payload"]["headers"],
                       "parts": [{"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(html.encode()).decode()}},
                                 {"mimeType": "text/plain", "headers": [{"name": "Content-Type", "value": "text/plain; charset=iso-8859-1"}],
                                  "body": {"data": base64.urlsafe_b64encode("Café deadline".encode("iso-8859-1")).decode()}},
                                 {"filename": "contract.pdf", "body": {"attachmentId": "a1"}}]}
    detail = normalize_message(data, include_body=True)
    assert detail.body_text == "Café deadline"
    assert detail.has_attachments
    earlier = gmail_payload("m1", "First decision.")
    earlier["internalDate"] = "1600000000000"
    thread = normalize_thread({"id": "t1", "messages": [data, earlier]})
    assert [m.id for m in thread.messages] == ["m1", "m2"]
    text, spans = analysis_text(thread.messages)
    assert text[spans[0]["body_start"]:spans[0]["body_end"]] == "First decision."


def test_refresh_and_revoked_token(gmail_env, monkeypatch):
    api, engine, settings, calls = gmail_env
    connect(api)
    with Session(engine) as db:
        record = db.scalar(select(GmailConnection))
        from datetime import timedelta
        record.expires_at = record.expires_at - timedelta(hours=2)
        db.commit()
    assert api.get("/api/v1/gmail/messages/m1").status_code == 200
    assert sum(str(call.url).endswith("/token") for call in calls) == 2

    async def revoked(_: dict):
        raise oauth.gmail_error(401, "gmail_auth_expired", "Reconnect Gmail")

    monkeypatch.setattr(oauth, "token_exchange", revoked)
    with Session(engine) as db:
        record = db.scalar(select(GmailConnection))
        record.expires_at = record.expires_at - timedelta(hours=2)
        db.commit()
    assert api.get("/api/v1/gmail/messages/m1").status_code == 401
    assert api.get("/api/v1/gmail/status").json()["connected"] is False


def test_oauth_denial_scope_failure_and_origin_guard(gmail_env, monkeypatch):
    api, _, _, calls = gmail_env
    forbidden = api.post("/api/v1/gmail/connect", headers={"Origin": "https://attacker.example"})
    assert forbidden.status_code == 403
    assert not calls
    first = api.post("/api/v1/gmail/connect").json()["authorization_url"]
    state = parse_qs(urlparse(first).query)["state"][0]
    denied = api.get("/api/v1/gmail/callback", params={"state": state, "error": "access_denied"}, follow_redirects=False)
    assert denied.status_code == 303 and denied.headers["location"].endswith("gmail=denied")
    assert api.get("/api/v1/gmail/status").json()["connected"] is False

    from app.integrations.gmail import router as gmail_router

    async def too_few_scopes(_: dict):
        return {"access_token": "secret", "refresh_token": "refresh", "expires_in": 3600,
                "scope": oauth.SCOPE_READ}

    monkeypatch.setattr(gmail_router, "token_exchange", too_few_scopes)
    second = api.post("/api/v1/gmail/connect").json()["authorization_url"]
    state = parse_qs(urlparse(second).query)["state"][0]
    assert api.get("/api/v1/gmail/callback", params={"state": state, "code": "code"}).status_code == 403
    assert api.get("/api/v1/gmail/status").json()["connected"] is False


def test_thread_import_is_on_demand_and_offsets_trace_to_email(gmail_env):
    api, engine, _, calls = gmail_env
    connect(api)
    project = api.post("/api/v1/projects", json={"name": "Client site"}).json()
    chat = api.post(f"/api/v1/projects/{project['id']}/chats", json={"title": "Thread"}).json()
    assert not any("/threads/" in str(call.url) for call in calls)
    result = api.post("/api/v1/gmail/imports", json={"project_id": project["id"], "chat_id": chat["id"],
                                                    "source_type": "thread", "source_id": "t1"})
    assert result.status_code == 201, result.text
    imported = result.json()
    assert imported["source_metadata"]["selection"] == "thread"
    source = imported["analysis"]["response"]["input"]["text"]
    for item in imported["source_metadata"]["messages"]:
        assert source[item["body_start"]:item["body_end"]] == item["original_content"]
    for req in imported["analysis"]["response"]["requirements"]:
        for evidence in req["evidence"]:
            assert source[evidence["start"]:evidence["end"]] == evidence["quote"]
    with Session(engine) as db:
        assert db.scalar(select(Message)).content == source


def test_thread_reply_anchors_to_latest_external_sender(gmail_env, monkeypatch):
    api, _, _, _ = gmail_env
    connect(api)
    project = api.post("/api/v1/projects", json={"name": "Client site"}).json()
    chat = api.post(f"/api/v1/projects/{project['id']}/chats", json={"title": "Thread"}).json()
    from app.integrations.gmail import service as gmail_service
    from app.integrations.gmail.normalizer import normalize_thread

    client_message = gmail_payload("m1", "Please build a website.")
    team_message = gmail_payload("m2", "We received the request.")
    team_message["internalDate"] = "1800000000000"
    team_message["payload"]["headers"][0]["value"] = "Team <team@example.com>"
    thread = normalize_thread({"id": "t1", "messages": [team_message, client_message]})

    async def selected_thread(*_):
        return thread

    monkeypatch.setattr(gmail_service, "get_thread", selected_thread)
    imported = api.post("/api/v1/gmail/imports", json={"project_id": project["id"], "chat_id": chat["id"],
                                                       "source_type": "thread", "source_id": "t1"})
    assert imported.status_code == 201, imported.text
    assert imported.json()["source_metadata"]["gmail_message_id"] == "m1"


@pytest.mark.parametrize("status,expected", [(401, "gmail_auth_expired"), (403, "gmail_permission_denied"),
                                               (404, "gmail_not_found"), (429, "gmail_rate_limited"),
                                               (500, "gmail_api_error")])
def test_google_api_error_mapping(gmail_env, monkeypatch, status, expected):
    api, _, _, _ = gmail_env
    connect(api)
    from httpx._client import AsyncClient as RealAsyncClient

    def failure(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": "simulated"})

    # The fixture has already patched AsyncClient; build a fresh MockTransport around its class.
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **kw: RealAsyncClient(transport=httpx.MockTransport(failure), **kw))
    result = api.get("/api/v1/gmail/messages/m1")
    assert result.status_code == (502 if status == 500 else status)
    assert result.json()["error"]["code"] == expected


def test_inbox_pagination_validation_and_no_body_fetch(gmail_env):
    api, _, _, calls = gmail_env
    connect(api)
    result = api.get("/api/v1/gmail/messages", params={"q": "subject:website", "page_token": "next-1", "page_size": 1})
    assert result.status_code == 200
    listing = [call for call in calls if call.url.path.endswith("/messages")]
    assert listing[-1].url.params["q"] == "subject:website"
    assert listing[-1].url.params["pageToken"] == "next-1"
    assert all(call.url.params.get("format") == "metadata" for call in calls if call.url.path.endswith("/messages/m1"))
    assert api.get("/api/v1/gmail/messages", params={"page_size": 0}).status_code == 422
    assert api.get("/api/v1/gmail/messages/bad.id").status_code == 422


def test_import_returns_service_error_when_gemini_provider_fails(gmail_env):
    api, _, _, _ = gmail_env
    connect(api)
    project = api.post("/api/v1/projects", json={"name": "Website"}).json()
    chat = api.post(f"/api/v1/projects/{project['id']}/chats", json={"title": "Email"}).json()

    class FailingProvider:
        async def extract(self, _: str, project_context: str = ""):
            raise RuntimeError("simulated provider outage")

    app.dependency_overrides[get_analysis_provider] = lambda: FailingProvider()
    result = api.post("/api/v1/gmail/imports", json={"project_id": project["id"], "chat_id": chat["id"],
                                                    "source_type": "message", "source_id": "m1"})
    assert result.status_code == 503, result.text
    assert result.json()["error"]["code"] == "gemini_unavailable"
    assert api.get(f"/api/v1/projects/{project['id']}/chats/{chat['id']}/analyses").json() == []
