from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.dependencies import current_user_required
from app.main import app
from app.models import Project, ProjectVersion, User
from sqlalchemy import select
from app.schemas import ExtractedRequirement, SourceEvidence


def test_owner_can_resolve_review_and_stale_review_is_rejected():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    user = User(id="owner", email="owner@example.com", display_name="Owner", password_hash="unused")
    evidence = SourceEvidence(source_id="client", quote="No online ordering.", start=0, end=19)
    proposed = ExtractedRequirement(id="r2", stable_id="new", category="feature",
                                    statement="No online ordering.", status="confirmed", confidence=0.8,
                                    evidence=[evidence], modality="prohibited", polarity="negative",
                                    verification={"state": "supported"})
    previous = proposed.model_copy(update={"id": "r1", "stable_id": "old",
                                   "statement": "Online ordering is required.", "polarity": "positive",
                                   "modality": "required"})
    snapshot = [
        {"stable_id": "old", "requirement": previous.model_dump(mode="json"), "lifecycle": "active",
         "history": [{"change": "new"}]},
        {"stable_id": "new", "requirement": proposed.model_dump(mode="json"), "lifecycle": "review",
         "review_reason": "Potential scope change", "conflicts_with": ["old"],
         "history": [{"change": "review"}]},
    ]
    with Session(engine, expire_on_commit=False) as session:
        session.add(user)
        session.add(Project(id="project", user_id=user.id, name="Shop", project_type="software",
                            requirement_ledger=snapshot))
        session.commit()

    def test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[current_user_required] = lambda: user
    try:
        with TestClient(app) as client:
            url = "/api/v1/projects/project/requirement-ledger/new/resolve"
            result = client.post(url, json={"decision": "accept", "expected_history_length": 1})
            assert result.status_code == 200, result.text
            records = result.json()["records"]
            assert [item["lifecycle"] for item in records] == ["superseded", "active"]
            with Session(engine) as session:
                versions = list(session.scalars(select(ProjectVersion).order_by(ProjectVersion.version_number)))
                assert len(versions) == 2
                assert [version.source_metadata["trigger"] for version in versions] == ["baseline", "owner_review"]
                assert {item["stable_id"]: item["lifecycle"] for item in versions[0].snapshot_json["requirements"]}["new"] == "review"
                assert {item["stable_id"]: item["lifecycle"] for item in versions[1].snapshot_json["requirements"]}["new"] == "active"
            stale = client.post(url, json={"decision": "reject", "expected_history_length": 1})
            assert stale.status_code == 409
            with Session(engine) as session:
                assert len(session.scalars(select(ProjectVersion)).all()) == 2
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
