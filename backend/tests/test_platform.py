from collections.abc import Iterator
from datetime import timedelta
import secrets

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.db import Base, get_db
from app.dependencies import get_analysis_provider
from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.models import GeminiBrief
from app.main import app
from app.models import Project, Session as AuthSession, User, utc_now


def _authenticate(client: TestClient, engine: Engine, email: str = "tester@example.com") -> str:
    now = utc_now()
    session_id = secrets.token_urlsafe(32)
    with Session(engine) as db:
        user = User(email=email, display_name="Tester", password_hash="$2b$12$abcdefghijklmnopqrstuvabcdefghijklmnopqrstuvabcdefghij")
        db.add(user)
        db.flush()
        user_id = user.id
        db.add(AuthSession(id=session_id, user_id=user_id, created_at=now, expires_at=now + timedelta(days=30), last_seen_at=now))
        db.commit()
    client.cookies.set(get_settings().session_cookie_name, session_id)
    return user_id


def test_complete_mock_project_analysis_and_brief_history(brief_response) -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/projects").status_code == 401
            _authenticate(client, engine)
            project_response = client.post("/api/v1/projects", json={"name": "Bakery website", "description": "Client project"})
            assert project_response.status_code == 201
            project_id = project_response.json()["id"]
            assert client.get("/api/v1/projects").json()[0]["id"] == project_id

            chat_response = client.post(f"/api/v1/projects/{project_id}/chats", json={"title": "Initial request"})
            assert chat_response.status_code == 201
            chat_id = chat_response.json()["id"]
            prefix = f"/api/v1/projects/{project_id}/chats/{chat_id}"

            blank = client.post(f"{prefix}/analyses", json={"text": "   "})
            assert blank.status_code == 422
            assert blank.json()["error"]["code"] == "validation_error"
            assert client.get(f"{prefix}/messages").json() == []

            original = "Build a modern website quickly."
            output = brief_response(original)
            app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(output)
            run_response = client.post(f"{prefix}/analyses", json={"text": original, "project_type": "software"})
            assert run_response.status_code == 201, run_response.text
            run = run_response.json()
            assert run["response"]["input"]["text"] == original
            assert run["response"]["requirements"]
            assert run["response"]["brief_markdown"] == output.brief_markdown
            run_id = run["id"]
            ledger = client.get(f"/api/v1/projects/{project_id}/requirement-ledger")
            assert ledger.status_code == 200
            assert ledger.json()["records"]
            assert ledger.json()["records"][0]["stable_id"] == run["response"]["requirements"][0]["stable_id"]

            assert client.get(f"{prefix}/messages").json()[0]["content"] == original
            assert client.get(f"{prefix}/analyses").json()[0]["id"] == run_id
            assert client.get(f"{prefix}/analyses/{run_id}").json()["response"] == run["response"]

            versions_url = f"{prefix}/analyses/{run_id}/brief-versions"
            initial = client.get(versions_url).json()
            assert len(initial) == 1 and initial[0]["version"] == 1
            assert initial[0]["content"] == run["response"]["brief_markdown"]
            edited = initial[0]["content"] + "\nReviewer note: ask about delivery date.\n"
            saved = client.post(versions_url, json={"content": edited, "base_version": 1})
            assert saved.status_code == 201
            assert saved.json()["version"] == 2
            assert [item["version"] for item in client.get(versions_url).json()] == [2, 1]
            assert client.get(f"{prefix}/analyses/{run_id}").json()["response"]["brief_markdown"] == initial[0]["content"]

            stale = client.post(versions_url, json={"content": "Overwrite", "base_version": 1})
            assert stale.status_code == 409
            assert stale.json()["error"]["code"] == "conflict"
            assert len(client.get(versions_url).json()) == 2

            assert client.patch(f"/api/v1/projects/{project_id}", json={"name": "Bakery refresh"}).json()["name"] == "Bakery refresh"
            assert client.patch(prefix, json={"title": "Revised request"}).json()["title"] == "Revised request"
            assert client.delete(prefix).status_code == 204
            assert client.get(prefix).status_code == 404
            assert client.delete(f"/api/v1/projects/{project_id}").status_code == 204
            assert client.get(f"/api/v1/projects/{project_id}").status_code == 404
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_project_creation_metadata_and_context_are_persisted_together() -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    try:
        with TestClient(app) as client:
            _authenticate(client, engine)
            payload = {"name": "  Device launch  ", "client_name": "Acme", "project_type": "hardware",
                       "deadline": "2027-03-15", "shared_context": "File: notes.txt\nBattery must last 8 hours.",
                       "context_files": [{"name": "notes.txt", "size": 26}]}
            response = client.post("/api/v1/projects", json=payload)
            assert response.status_code == 201, response.text
            project = response.json()
            assert (project["name"], project["client_name"], project["project_type"], project["deadline"]) == (
                "Device launch", "Acme", "hardware", "2027-03-15")
            assert project["context_files"] == payload["context_files"]
            assert client.get(f"/api/v1/projects/{project['id']}/context").json()["shared_context"] == payload["shared_context"]
            updated = client.patch(f"/api/v1/projects/{project['id']}", json={
                "client_name": "Acme Labs", "deadline": None,
                "shared_context": "File: revision.md\nUpdated scope.",
                "context_files": [{"name": "revision.md", "size": 14}],
            })
            assert updated.status_code == 200, updated.text
            assert updated.json()["context_files"] == [{"name": "revision.md", "size": 14}]
            assert updated.json()["deadline"] is None
            assert client.get(f"/api/v1/projects/{project['id']}/context").json()["shared_context"] == "File: revision.md\nUpdated scope."
            assert client.get("/api/v1/projects").json()[0]["deadline"] is None
            legacy = client.post("/api/v1/projects", json={"name": "Legacy"}).json()
            assert legacy["client_name"] is None and legacy["deadline"] is None
            assert legacy["project_type"] == "unknown" and legacy["context_files"] == []
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_project_metadata_inference_and_manual_clear(brief_response) -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(brief_response("March 15, 2027", statement="Deliver by March 15, 2027.", category="deadline"))
    try:
        with TestClient(app) as client:
            _authenticate(client, engine)
            project = client.post("/api/v1/projects", json={"name": "Inventory"}).json()
            project_id = project["id"]
            assert project["project_type"] == "unknown" and project["metadata_state"] == {}
            first = client.post("/api/v1/analyses/quick", json={
                "project_id": project_id, "request_token": "metadata-one",
                "input": {"text": "We at Acme Technologies need a web application completed by March 15, 2027."},
            })
            assert first.status_code == 201, first.text
            updated = client.get(f"/api/v1/projects/{project_id}").json()
            assert updated["client_name"] == "Acme Technologies"
            assert updated["project_type"] == "software"
            assert updated["deadline"] == "2027-03-15"
            assert updated["metadata_state"]["deadline"]["source"] == "inferred"
            cleared = client.patch(f"/api/v1/projects/{project_id}", json={"deadline": None}).json()
            assert cleared["metadata_state"]["deadline"]["locked"] is True
            app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(brief_response("April 15, 2027", statement="Deliver by April 15, 2027.", category="deadline"))
            later = client.post("/api/v1/analyses/quick", json={
                "project_id": project_id, "request_token": "metadata-two",
                "input": {"text": "Complete the web application by April 15, 2027."},
            })
            assert later.status_code == 201, later.text
            assert client.get(f"/api/v1/projects/{project_id}").json()["deadline"] is None
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_validation_and_missing_project_use_consistent_errors() -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    try:
        with TestClient(app) as client:
            _authenticate(client, engine)
            with Session(engine) as db:
                orphan = Project(user_id=None, name="Legacy orphan", description="")
                db.add(orphan)
                db.commit()
                orphan_id = orphan.id
            assert client.get("/api/v1/projects").json() == []
            assert client.get(f"/api/v1/projects/{orphan_id}").status_code == 404
            invalid = client.post("/api/v1/projects", json={"name": "   "})
            assert invalid.status_code == 422
            assert invalid.json()["error"]["code"] == "validation_error"
            missing = client.get("/api/v1/projects/unknown")
            assert missing.status_code == 404
            assert missing.json()["error"]["code"] == "not_found"
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_project_context_and_knowledge_endpoints(brief_response) -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    try:
        with TestClient(app) as client:
            _authenticate(client, engine)
            project_id = client.post("/api/v1/projects", json={"name": "Workspace"}).json()["id"]
            assert client.get(f"/api/v1/projects/{project_id}/context").json()["shared_context"] == ""
            updated = client.put(
                f"/api/v1/projects/{project_id}/context",
                json={"shared_context": "Target launch quarter is Q2 2027."},
            )
            assert updated.status_code == 200
            assert updated.json()["shared_context"].startswith("Target launch")

            empty_knowledge = client.get(f"/api/v1/projects/{project_id}/knowledge").json()
            assert empty_knowledge["confirmed_requirements"] == []
            assert empty_knowledge["shared_context"].startswith("Target launch")

            chat_id = client.post(
                f"/api/v1/projects/{project_id}/chats", json={"title": "Round 1"},
            ).json()["id"]
            prefix = f"/api/v1/projects/{project_id}/chats/{chat_id}/analyses"
            class RecordingProvider(MockGeminiProvider):
                contexts = []

                async def extract(self, markdown, project_context=""):
                    self.contexts.append(project_context)
                    return await super().extract(markdown, project_context)

            provider = RecordingProvider(brief_response("5 pages", statement="Build 5 pages."))
            app.dependency_overrides[get_analysis_provider] = lambda: provider
            first = client.post(prefix, json={"text": "Build 5 pages within 2 weeks for $5,000 by March 15, 2027.", "project_type": "software"})
            assert first.status_code == 201

            # Second message in a new chat inside the same project.
            second_chat_id = client.post(
                f"/api/v1/projects/{project_id}/chats", json={"title": "Round 2"},
            ).json()["id"]
            provider.extraction = brief_response("contact page", statement="Include a contact page.")
            follow_up = client.post(
                f"/api/v1/projects/{project_id}/chats/{second_chat_id}/analyses",
                json={"text": "Also include a contact page.", "project_type": "software"},
            )
            assert follow_up.status_code == 201
            response = follow_up.json()["response"]
            carried = [req for req in response["requirements"] if req["id"].startswith("carry-")]
            assert carried == [], "code must not append or reclassify the model's requirements"
            assert "Build 5 pages." in provider.contexts[-1]
            assert response["brief_markdown"] == provider.extraction.brief_markdown
            assert not any("Carried" in warning for warning in response["warnings"])

            knowledge = client.get(f"/api/v1/projects/{project_id}/knowledge").json()
            assert knowledge["confirmed_requirements"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_standalone_and_persisted_routes_share_provider_dependency() -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    provider = MockGeminiProvider()

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_analysis_provider] = lambda: provider
    try:
        with TestClient(app) as client:
            _authenticate(client, engine)
            project_id = client.post("/api/v1/projects", json={"name": "Shared provider"}).json()["id"]
            chat_id = client.post(f"/api/v1/projects/{project_id}/chats", json={"title": "Request"}).json()["id"]
            payload = {"text": "Build a modern website quickly.", "project_type": "software"}
            standalone = client.post("/api/v1/analyze", json=payload)
            persisted = client.post(f"/api/v1/projects/{project_id}/chats/{chat_id}/analyses", json=payload)
            assert standalone.status_code == 200
            assert persisted.status_code == 201
            assert provider.extract_calls == 2
            assert standalone.json()["analysis_status"] == persisted.json()["response"]["analysis_status"]
            assert standalone.json()["requirements"] == persisted.json()["response"]["requirements"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_feedback_revision_is_saved_as_the_initial_editable_brief() -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    initial = GeminiBrief(brief_markdown="# Budget\nBudget is $7,000.", requirements=[], questions=[])
    corrected = GeminiBrief(brief_markdown="# Budget\nBudget is $5,000.", requirements=[], questions=[])
    provider = MockGeminiProvider(initial, revisions=[corrected])
    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_analysis_provider] = lambda: provider
    try:
        with TestClient(app) as client:
            _authenticate(client, engine)
            project_id = client.post("/api/v1/projects", json={"name": "Website"}).json()["id"]
            chat_id = client.post(f"/api/v1/projects/{project_id}/chats", json={"title": "Budget"}).json()["id"]
            prefix = f"/api/v1/projects/{project_id}/chats/{chat_id}/analyses"
            result = client.post(prefix, json={"text": "Budget is $5,000."})
            assert result.status_code == 201, result.text
            run = result.json()
            assert run["response"]["brief_markdown"] == corrected.brief_markdown
            assert run["response"]["verification"]["revision_attempts"] == 1
            versions = client.get(f"{prefix}/{run['id']}/brief-versions").json()
            assert versions[0]["version"] == 1
            assert versions[0]["content"] == corrected.brief_markdown
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
