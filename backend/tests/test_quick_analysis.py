"""Offline tests for POST /api/v1/analyses/quick and the title helper."""

from collections.abc import Iterator
from datetime import timedelta

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import reset_rate_limits
from app.config import Settings, get_settings
from app.dependencies import get_analysis_provider
from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.models import GeminiExtraction
from app.db import Base, get_db
from app.main import app
from app.models import AnalysisRun, Chat, Project, QuickAnalysisToken, utc_now
from app.titles import derive_chat_title, derive_project_title, refine_title_from_response


@pytest.fixture
def auth_env():
    reset_rate_limits()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    settings = Settings()

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as client:
            client.post("/auth/signup", json={"email": "runner@example.com", "password": "password123"})
            yield client, engine, settings
    finally:
        reset_rate_limits()
        app.dependency_overrides.clear()
        engine.dispose()


def _quick(client: TestClient, **overrides) -> dict:
    body = {
        "input": {"text": "Need a landing page by Friday — colors TBD.", "project_type": "software"},
        "request_token": "tok-aaa",
    }
    body.update(overrides)
    res = client.post("/api/v1/analyses/quick", json=body)
    assert res.status_code == 201, res.text
    return res.json()


def test_title_helper_truncates_strips_punctuation_and_falls_back() -> None:
    assert derive_project_title("  Hello world!  ") == "Hello world"
    assert derive_project_title("") == "Untitled project"
    assert derive_chat_title(None) == "New chat"
    # Long input is cut at the previous word boundary
    long = "lorem ipsum " * 20
    assert len(derive_project_title(long)) <= 60
    assert not derive_project_title(long).endswith(" ")


def test_chat_title_fallback_extracts_short_request_keywords() -> None:
    assert derive_chat_title("Need a landing page by Friday — colors TBD.") == "Landing Page"
    assert derive_chat_title("Build a bakery website with online ordering and a contact page.") == "Bakery Website"
    assert derive_chat_title("Build a website with online ordering by March 15, 2027.") == "Website with Online Ordering"
    assert derive_chat_title("Build a website; a landing page may be added later.") == "Website"
    assert derive_chat_title("Please review and simplify client onboarding workflow.") == "Review Simplify Client Onboarding"
    email = "From: Client <client@example.com>\nSubject: Bakery website\n\nPlease build a four-page bakery website."
    assert derive_chat_title(email) == "Four-Page Bakery Website"


def test_quick_analysis_creates_project_chat_and_run(auth_env) -> None:
    client, engine, _ = auth_env
    body = _quick(client)
    assert body["created_project"] is True
    assert body["created_chat"] is True
    assert body["project_id"] and body["chat_id"]
    assert body["run"]["response"]["input"]["text"].startswith("Need a landing page")
    assert body["run"]["response"]["chat_title"] == "Landing Page"

    refined = refine_title_from_response(body["run"]["response"])
    with Session(engine) as db:
        assert db.scalar(select(Project).where(Project.id == body["project_id"])) is not None
        chat = db.scalar(select(Chat).where(Chat.id == body["chat_id"]))
        assert chat is not None and chat.project_id == body["project_id"]
        expected = (refined or derive_chat_title("Need a landing page by Friday — colors TBD."))[:120]
        assert chat.title == expected


def test_quick_analysis_uses_generated_title_for_new_chat(auth_env) -> None:
    client, engine, _ = auth_env
    app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(GeminiExtraction(title="Bakery landing page"))
    body = _quick(client, request_token="tok-generated-title")
    assert body["run"]["response"]["chat_title"] == "Bakery landing page"
    with Session(engine) as db:
        chat = db.scalar(select(Chat).where(Chat.id == body["chat_id"]))
        assert chat is not None and chat.title == "Bakery landing page"


def test_first_analysis_names_placeholder_chat_without_renaming_followups(auth_env) -> None:
    client, _, _ = auth_env
    project = client.post("/api/v1/projects", json={"name": "Bakery"}).json()
    chat = client.post(f"/api/v1/projects/{project['id']}/chats", json={"title": "New chat"}).json()
    url = f"/api/v1/projects/{project['id']}/chats/{chat['id']}"
    app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(GeminiExtraction(title="Bakery landing page"))
    first = client.post(f"{url}/analyses", json={"text": "Build a bakery landing page."})
    assert first.status_code == 201
    assert client.get(url).json()["title"] == "Bakery landing page"
    app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(GeminiExtraction(title="Add online ordering"))
    followup = client.post(f"{url}/analyses", json={"text": "Also add online ordering."})
    assert followup.status_code == 201
    assert client.get(url).json()["title"] == "Bakery landing page"


def test_quick_analysis_is_idempotent_on_request_token(auth_env) -> None:
    client, engine, _ = auth_env
    first = _quick(client)
    second = _quick(client)  # same token "tok-aaa"
    assert second["project_id"] == first["project_id"]
    assert second["chat_id"] == first["chat_id"]
    assert second["run"]["id"] == first["run"]["id"]
    assert second["created_project"] is False
    assert second["created_chat"] is False
    with Session(engine) as db:
        assert len(db.scalars(select(Project)).all()) == 1
        assert len(db.scalars(select(Chat)).all()) == 1
        assert len(db.scalars(select(AnalysisRun)).all()) == 1


def test_quick_analysis_reuses_existing_project_when_passed(auth_env) -> None:
    client, _, _ = auth_env
    first = _quick(client, request_token="tok-a")
    second = _quick(client, request_token="tok-b", project_id=first["project_id"])
    assert second["project_id"] == first["project_id"]
    assert second["created_project"] is False
    # new chat under same project
    assert second["chat_id"] != first["chat_id"]
    assert second["created_chat"] is True


def test_quick_analysis_cross_user_project_returns_404(auth_env) -> None:
    _, _, _ = auth_env
    with TestClient(app) as alt:
        alt.post("/auth/signup", json={"email": "other@example.com", "password": "password123"})
        proj = alt.post("/api/v1/projects", json={"name": "Other"}).json()
    res = auth_env[0].post(
        "/api/v1/analyses/quick",
        json={"project_id": proj["id"], "input": {"text": "hi", "project_type": "software"}, "request_token": "tx"},
    )
    assert res.status_code == 404


def test_quick_analysis_blank_input_returns_422(auth_env) -> None:
    client, _, _ = auth_env
    res = client.post(
        "/api/v1/analyses/quick",
        json={"input": {"text": "   ", "project_type": "software"}, "request_token": "tok-blank"},
    )
    assert res.status_code == 422


def test_quick_analysis_token_gc_removes_rows_older_than_24h(auth_env) -> None:
    client, engine, _ = auth_env
    body = _quick(client, request_token="tok-old")
    with Session(engine) as db:
        tok = db.scalar(select(QuickAnalysisToken).where(QuickAnalysisToken.token == "tok-old"))
        assert tok is not None
        tok.created_at = utc_now() - timedelta(hours=25)
        db.commit()
    _quick(client, request_token="tok-new")
    with Session(engine) as db:
        tokens = db.scalars(select(QuickAnalysisToken)).all()
        assert {t.token for t in tokens} == {"tok-new"}
        # the old project/chat/run still exist
        assert db.scalar(select(Project).where(Project.id == body["project_id"])) is not None


def test_refine_title_uses_only_explicit_analysis_title() -> None:
    assert refine_title_from_response(
        {"chat_title": "Bakery landing page", "brief_markdown": "# Draft brief\n\nBody."},
    ) == "Bakery landing page"
    assert refine_title_from_response(
        {"brief_markdown": "# Draft brief", "requirements": [{"status": "confirmed", "statement": "Deliver by Friday."}]},
    ) is None
    assert refine_title_from_response({"chat_title": "Draft brief"}) is None
    assert refine_title_from_response({"brief_markdown": "", "requirements": []}) is None


def test_quick_analysis_renames_auto_created_project_and_chat_when_response_offers_a_title(auth_env) -> None:
    client, engine, _ = auth_env
    body = _quick(client, request_token="tok-rename")
    # An explicit analysis title replaces the initial text-derived title.
    with Session(engine) as db:
        project = db.scalar(select(Project).where(Project.id == body["project_id"]))
        chat = db.scalar(select(Chat).where(Chat.id == body["chat_id"]))
        assert project is not None and chat is not None
        refined = refine_title_from_response(body["run"]["response"])
        if refined:
            assert project.name == refined[:120]
            assert chat.title == refined[:120]
        else:
            # No refinement available -> fall back to the derived title.
            assert project.name == derive_project_title(body["run"]["response"]["input"]["text"])
