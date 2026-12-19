from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app


def _setup_client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    return engine


def test_project_versions_http_api_crud_pagination_idempotency_and_auth():
    engine = _setup_client()
    try:
        with TestClient(app) as client:
            # Unauthenticated -> 401
            assert client.get("/api/v1/projects/p1/versions").status_code == 401

            assert client.post("/auth/signup", json={"email": "pv@example.com", "password": "Password123!"}).status_code == 201
            p1 = client.post("/api/v1/projects", json={"name": "P1", "project_type": "software"}).json()["id"]
            p2 = client.post("/api/v1/projects", json={"name": "P2", "project_type": "software"}).json()["id"]

            # Empty latest -> 404
            assert client.get(f"/api/v1/projects/{p1}/versions/latest").status_code == 404

            # POST creates v1 (verifies route handler no longer shadows service!)
            v1_resp = client.post(
                f"/api/v1/projects/{p1}/versions",
                json={
                    "title": "Manual v1",
                    "description": "Initial manual snapshot",
                    "snapshot_format": "manual_snapshot",
                    "schema_version": 1,
                    "snapshot": {"brief_markdown": "# v1"},
                    "idempotency_key": "manual-1",
                },
            )
            assert v1_resp.status_code == 201
            v1 = v1_resp.json()
            assert v1["version_number"] == 1
            assert v1["snapshot"] == {"brief_markdown": "# v1"}

            # Idempotent replay returns v1
            replay = client.post(
                f"/api/v1/projects/{p1}/versions",
                json={
                    "title": "Manual v1",
                    "description": "Initial manual snapshot",
                    "snapshot_format": "manual_snapshot",
                    "schema_version": 1,
                    "snapshot": {"brief_markdown": "# v1"},
                    "idempotency_key": "manual-1",
                },
            )
            assert replay.status_code == 201
            assert replay.json()["id"] == v1["id"]

            # Conflicting idempotency key -> 409
            conflict = client.post(
                f"/api/v1/projects/{p1}/versions",
                json={
                    "title": "Different",
                    "snapshot_format": "manual_snapshot",
                    "schema_version": 1,
                    "snapshot": {"brief_markdown": "# v1"},
                    "idempotency_key": "manual-1",
                },
            )
            assert conflict.status_code == 409

            # Create v2 and v3 for pagination
            v2 = client.post(
                f"/api/v1/projects/{p1}/versions",
                json={"title": "Manual v2", "snapshot_format": "manual_snapshot", "schema_version": 1, "snapshot": {"brief_markdown": "# v2"}},
            ).json()
            v3 = client.post(
                f"/api/v1/projects/{p1}/versions",
                json={"title": "Manual v3", "snapshot_format": "manual_snapshot", "schema_version": 1, "snapshot": {"brief_markdown": "# v3"}},
            ).json()
            assert v3["version_number"] == 3

            # Latest -> v3
            latest = client.get(f"/api/v1/projects/{p1}/versions/latest")
            assert latest.status_code == 200
            assert latest.json()["id"] == v3["id"]

            # Pagination
            page1 = client.get(f"/api/v1/projects/{p1}/versions?limit=2").json()
            assert [item["version_number"] for item in page1["items"]] == [3, 2]
            assert page1["next_before_version"] == 2
            page2 = client.get(f"/api/v1/projects/{p1}/versions?limit=2&before_version=2").json()
            assert [item["version_number"] for item in page2["items"]] == [1]
            assert page2["next_before_version"] is None

            # Individual retrieval & cross-project rejection
            assert client.get(f"/api/v1/projects/{p1}/versions/{v2['id']}").status_code == 200
            assert client.get(f"/api/v1/projects/{p2}/versions/{v2['id']}").status_code == 404

            # Cross-user rejection
            with TestClient(app) as other:
                assert other.post("/auth/signup", json={"email": "otherpv@example.com", "password": "Password123!"}).status_code == 201
                assert other.get(f"/api/v1/projects/{p1}/versions").status_code == 404
                assert other.get(f"/api/v1/projects/{p1}/versions/{v1['id']}").status_code == 404
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
