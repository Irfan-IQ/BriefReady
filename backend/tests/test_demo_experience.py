from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.demo.lifecycle import cleanup_expired_demo_sessions
from app.main import app
from app.models import DemoSession, Project, ProjectVersion, Session as AuthSession, User, utc_now
from app.version_tracking.capture import trusted_canonical_version


def _setup_engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _enable_fks(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    return engine


def test_isolated_demo_sessions_pulse_seed_and_version_comparison():
    engine = _setup_engine()
    try:
        with TestClient(app) as client_a, TestClient(app) as client_b:
            # Visitor A & B each start an isolated demo session
            resp_a = client_a.post("/auth/demo-login")
            resp_b = client_b.post("/auth/demo-login")
            assert resp_a.status_code == 200
            assert resp_b.status_code == 200
            user_a = resp_a.json()["user"]
            user_b = resp_b.json()["user"]
            assert user_a["is_demo"] is True
            assert user_b["is_demo"] is True
            assert user_a["id"] != user_b["id"]
            assert user_a["email"] != user_b["email"]
            assert "password" not in user_a

            # Refresh / repeat demo-login restores same identity (no duplicate)
            assert client_a.get("/auth/me").json()["user"]["id"] == user_a["id"]
            assert client_a.post("/auth/demo-login").json()["user"]["id"] == user_a["id"]

            # Both receive Pulse Booking Platform with 2 chats (PDF baseline + simulated update), 2 versions, and a published form
            proj_a = client_a.get("/api/v1/projects").json()[0]
            proj_b = client_b.get("/api/v1/projects").json()[0]
            assert proj_a["id"] != proj_b["id"]
            assert proj_a["name"] == "Pulse Booking Platform"
            assert proj_a["client_name"] == "Pulse Technologies"

            chats_a = client_a.get(f"/api/v1/projects/{proj_a['id']}/chats").json()
            assert len(chats_a) == 2

            # Visitor A edits project name; Visitor B does NOT see the change
            client_a.patch(f"/api/v1/projects/{proj_a['id']}", json={"name": "Visitor A Edited Pulse"})
            assert client_b.get(f"/api/v1/projects/{proj_b['id']}").json()["name"] == "Pulse Booking Platform"
            # Cross-visitor access denied
            assert client_a.get(f"/api/v1/projects/{proj_b['id']}").status_code == 404

            # Verify analyses and BriefVersions on the PDF baseline chat
            conv1 = next(c for c in chats_a if c["title"] == "Pulse Client Brief (PDF)")
            runs = client_a.get(f"/api/v1/projects/{proj_a['id']}/chats/{conv1['id']}/analyses").json()
            assert len(runs) == 1
            briefs = client_a.get(f"/api/v1/projects/{proj_a['id']}/chats/{conv1['id']}/analyses/{runs[0]['id']}/brief-versions").json()
            assert len(briefs) == 1

            # Verify trusted canonical ProjectVersions V1 (PDF baseline) and V2 (simulated)
            hist = client_a.get(f"/api/v1/projects/{proj_a['id']}/versions").json()["items"]
            assert [v["version_number"] for v in hist] == [2, 1]
            v2_id, v1_id = hist[0]["id"], hist[1]["id"]
            assert "Simulated" in hist[0]["title"]

            with Session(engine) as db:
                for vid in (v1_id, v2_id):
                    row = db.get(ProjectVersion, vid)
                    assert trusted_canonical_version(row) is True

            # Compare V1 -> V2
            cmp12 = client_a.post(
                f"/api/v1/projects/{proj_a['id']}/versions/compare",
                json={"base_version_id": v1_id, "target_version_id": v2_id, "include_graph": True},
            )
            assert cmp12.status_code == 200
            data12 = cmp12.json()
            assert len(data12["graph"]["nodes"]) > 0
            assert (data12["summary"]["clarified"] + data12["summary"]["modified"] + data12["summary"]["added"]) >= 1

            # Verify seeded published ClarificationForm exists with the 4 verified open questions from the PDF
            forms = client_a.get(f"/api/v1/clarification-form/projects/{proj_a['id']}").json()
            assert len(forms) == 1
            assert forms[0]["status"] == "published"
            form_detail = client_a.get(f"/api/v1/clarification-form/manage/{forms[0]['id']}").json()
            assert len(form_detail["questions"]) == 4

            # Verify one-click generate-and-publish works directly from the PDF baseline chat without stale warnings
            gen_pub = client_a.post(
                f"/api/v1/clarification-form/projects/{proj_a['id']}/generate-and-publish",
                json={
                    "source_type": "analysis_run",
                    "analysis_run_id": runs[0]["id"],
                    "title": "Pulse Fresh Form",
                },
            )
            assert gen_pub.status_code == 201, gen_pub.text
            assert gen_pub.json()["status"] == "published"
            assert len(gen_pub.json()["questions"]) == 4
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_demo_expiry_and_safe_cleanup_preserves_normal_and_active_users():
    engine = _setup_engine()
    try:
        with TestClient(app) as client_demo, TestClient(app) as client_real:
            demo_user = client_demo.post("/auth/demo-login").json()["user"]
            real_user = client_real.post(
                "/auth/signup", json={"email": "real@example.com", "password": "Password123!"}
            ).json()["user"]

            # Active demo session is NOT cleaned up
            with Session(engine) as db:
                assert cleanup_expired_demo_sessions(db) == 0
                assert db.get(User, demo_user["id"]) is not None

            # Expire demo session & its auth session
            with Session(engine) as db:
                past = utc_now() - timedelta(minutes=5)
                ds = db.scalar(select(DemoSession).where(DemoSession.user_id == demo_user["id"]))
                ds.expires_at = past
                for s in db.scalars(select(AuthSession).where(AuthSession.user_id == demo_user["id"])):
                    s.expires_at = past
                db.commit()

            # Expired demo session cannot authenticate
            assert client_demo.get("/auth/me").status_code == 401

            # Cleanup deletes expired demo user + cascades, preserves real user
            with Session(engine) as db:
                deleted = cleanup_expired_demo_sessions(db)
                db.commit()
                assert deleted == 1
                assert db.get(User, demo_user["id"]) is None
                assert db.scalars(select(Project).where(Project.user_id == demo_user["id"])).all() == []
                assert db.get(User, real_user["id"]) is not None
                # Idempotent second run
                assert cleanup_expired_demo_sessions(db) == 0
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
