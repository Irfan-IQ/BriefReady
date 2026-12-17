import math
import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Project, User
from app.project_versions import MAX_NESTING_DEPTH, SnapshotCreateRequest, ProjectVersionService
from app.routes.project_versions import list_project_versions, router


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
