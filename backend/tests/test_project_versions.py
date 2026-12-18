import math
from collections.abc import Iterator
from datetime import timedelta
import secrets
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.db import Base, get_db
from app.main import app
from app.models import Project, Session as AuthSession, User, utc_now
from app.project_versions import MAX_NESTING_DEPTH, SnapshotCreateRequest, ProjectVersionService
from app.version_tracking.capture import capture_project_version
from test_version_tracking_snapshots import record
from app.routes.project_versions import _comparison_cache, list_project_versions, router


def request(**overrides):
    values = {
        "title": "Initial scope",
        "description": "Manual snapshot",
        "snapshot_format": "manual_snapshot",
        "schema_version": 1,
        "snapshot": {"brief_markdown": "# Scope"},
    }
    values.update(overrides)
    return SnapshotCreateRequest(**values)


def test_snapshot_contract_accepts_arbitrary_json_object_and_digest_is_stable():
    first = request(snapshot={"b": [2, 1], "a": "x"})
    second = request(snapshot={"a": "x", "b": [2, 1]})
    assert ProjectVersionService._digest(first, include_metadata=False) == ProjectVersionService._digest(second, include_metadata=False)


def test_snapshot_contract_rejects_invalid_values_and_depth():
    with pytest.raises(ValidationError):
        request(title="   ")
    with pytest.raises(ValidationError):
        request(schema_version=0)
    with pytest.raises(ValidationError):
        request(snapshot={"bad": math.inf})
    nested = value = {}
    for _ in range(MAX_NESTING_DEPTH + 2):
        value["next"] = {}
        value = value["next"]
    with pytest.raises(ValidationError):
        request(snapshot=nested)


def test_snapshot_contract_rejects_unknown_outer_fields():
    with pytest.raises(ValidationError):
        request(requirements=[])


def test_history_cursor_uses_last_returned_version_without_skips_or_duplicates():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(email="versions@example.com", password_hash="test")
            db.add(user)
            db.flush()
            project = Project(user_id=user.id, name="Versions")
            db.add(project)
            db.commit()
            for number in range(5):
                ProjectVersionService.create(db, user, project.id, request(title=f"Version {number}"))

            first = list_project_versions(project.id, limit=2, before_version=None, current_user=user, db=db)
            second = list_project_versions(project.id, limit=2, before_version=first.next_before_version,
                                           current_user=user, db=db)
            third = list_project_versions(project.id, limit=2, before_version=second.next_before_version,
                                          current_user=user, db=db)

            assert [item.version_number for item in first.items] == [5, 4]
            assert [item.version_number for item in second.items] == [3, 2]
            assert [item.version_number for item in third.items] == [1]
            assert first.next_before_version == 4
            assert second.next_before_version == 2
            assert third.next_before_version is None
            assert len({item.id for page in (first, second, third) for item in page.items}) == 5
    finally:
        engine.dispose()


def test_every_project_version_route_reuses_platform_gmail_guard():
    for route in router.routes:
        assert any(dependency.call.__name__ == "_guard_gmail_project" for dependency in route.dependant.dependencies)


def test_project_version_http_create_history_latest_detail_and_access():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def test_db() -> Iterator[Session]:
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    try:
        with TestClient(app) as client:
            with Session(engine) as db:
                owner = User(email="version-owner@example.com", password_hash="test")
                other = User(email="version-other@example.com", password_hash="test")
                db.add_all([owner, other])
                db.flush()
                project = Project(user_id=owner.id, name="Version project")
                foreign = Project(user_id=other.id, name="Foreign project")
                db.add_all([project, foreign])
                now = utc_now()
                token = secrets.token_urlsafe(32)
                db.add(AuthSession(id=token, user_id=owner.id, created_at=now,
                                   expires_at=now + timedelta(days=1), last_seen_at=now))
                db.commit()
                project_id, foreign_id = project.id, foreign.id
            url = f"/api/v1/projects/{project_id}/versions"
            assert client.get(url).status_code == 401
            client.cookies.set(get_settings().session_cookie_name, token)
            created = client.post(url, json=request(idempotency_key="once").model_dump())
            assert created.status_code == 201, created.text
            version_id = created.json()["id"]
            assert created.json()["snapshot"] == {"brief_markdown": "# Scope"}
            assert client.post(url, json=request(idempotency_key="once").model_dump()).json()["id"] == version_id
            assert client.post(url, json=request(idempotency_key="once", title="Changed").model_dump()).status_code == 409
            assert client.get(url).json()["items"][0]["id"] == version_id
            assert client.get(f"{url}/latest").json()["id"] == version_id
            assert client.get(f"{url}/{version_id}").json()["snapshot"]["brief_markdown"] == "# Scope"
            assert client.get(f"/api/v1/projects/{foreign_id}/versions/{version_id}").status_code == 404
            assert client.post(f"{url}/canonical-checkpoint").status_code == 409
            compare_url = f"{url}/compare"
            assert client.post(compare_url, json={"base_version_id": version_id,
                                                  "target_version_id": version_id}).status_code == 422
            with Session(engine) as db:
                project = db.get(Project, project_id)
                project.project_type = "software"
                project.requirement_ledger = [record()]
                db.commit()
            checkpoint = client.post(f"{url}/canonical-checkpoint")
            assert checkpoint.status_code == 201, checkpoint.text
            assert client.post(f"{url}/canonical-checkpoint").status_code == 200
            with Session(engine) as db:
                project = db.get(Project, project_id)
                base = capture_project_version(db, project, project.user_id, trigger="checkpoint",
                                               operation_id="base", ledger=[record()])
                updated = record()
                updated["requirement"]["statement"] = "Online ordering with UPI is required."
                target = capture_project_version(db, project, project.user_id, trigger="checkpoint",
                                                 operation_id="target", ledger=[updated])
                db.commit()
                base_id, target_id = base.id, target.id
            response = client.post(compare_url, json={"base_version_id": base_id,
                                                      "target_version_id": target_id, "include_graph": True})
            assert response.status_code == 200, response.text
            assert response.json()["summary"]["modified"] == 1
            assert response.json()["graph"]["edges"]
            filtered = client.post(compare_url, json={"base_version_id": base_id,
                                                      "target_version_id": target_id,
                                                      "include_graph": True,
                                                      "graph_change_types": ["added"]})
            assert filtered.status_code == 200
            assert filtered.json()["graph"]["nodes"] == []
            cache_size = len(_comparison_cache)
            assert client.post(compare_url, json={"base_version_id": base_id,
                                                  "target_version_id": target_id,
                                                  "include_graph": True}).json() == response.json()
            assert len(_comparison_cache) == cache_size
            same = client.post(compare_url, json={"base_version_id": base_id,
                                                  "target_version_id": base_id})
            assert same.status_code == 200 and same.json()["summary"]["common"] == 1
            assert client.post(compare_url, json={"base_version_id": target_id,
                                                  "target_version_id": base_id}).status_code == 200
            assert client.post(compare_url, json={"base_version_id": version_id,
                                                  "target_version_id": base_id}).status_code == 422
            assert client.post(f"/api/v1/projects/{foreign_id}/versions/compare",
                               json={"base_version_id": base_id, "target_version_id": target_id}).status_code == 404
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
