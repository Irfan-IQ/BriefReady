"""Tests for atomic generate-and-publish endpoints and standalone clarification forms."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.ledger import AtomicExtraction, AtomicRequirement, Modality
from app.analysis.segments import segment_source
from app.db import Base, get_db
from app.dependencies import get_analysis_provider
from app.main import app
from app.models import ClarificationForm
from app.schemas import ClarificationQuestion, RequirementCategory, RequirementStatus


def _setup_client(*, with_questions: bool = True):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as db:
            yield db

    text = "Build a scheduling platform for small businesses with online booking."
    segs = segment_source(text, "client_request")
    questions = (
        [
            ClarificationQuestion(
                id="q1",
                question="What is the maximum budget in USD?",
                priority=1,
                requirement_ids=["r2"],
                reason="No budget was provided.",
                ambiguity="missing",
                blocking=True,
            )
        ]
        if with_questions
        else []
    )
    reqs = [
        AtomicRequirement(
            id="r1",
            statement="Build a scheduling platform with online booking.",
            category=RequirementCategory.DELIVERABLE,
            status=RequirementStatus.CONFIRMED,
            modality=Modality.REQUIRED,
            polarity="positive",
            evidence_ids=[segs[0].id],
        ),
    ]
    if with_questions:
        reqs.append(
            AtomicRequirement(
                id="r2",
                statement="The budget has not been specified.",
                category=RequirementCategory.CONSTRAINT,
                status=RequirementStatus.MISSING,
                modality=Modality.UNDECIDED,
                polarity="positive",
                evidence_ids=[],
                gap_origin="inferred",
            )
        )
    extraction = AtomicExtraction(
        title="Scheduling Platform",
        objective="Build a scheduling platform",
        requirements=reqs,
        questions=questions,
    )
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(extraction)
    return engine


def _create_standalone_run(client: TestClient, title: str = "Standalone Inquiry") -> tuple[str, str]:
    res = client.post(
        "/api/v1/analyses/quick",
        json={
            "input": {"text": "Build a scheduling platform for small businesses with online booking."},
            "request_token": str(uuid.uuid4()),
            "title": title,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return body["chat_id"], body["run"]["id"]


def _sample_answers(questions: list[dict]) -> dict:
    answers: dict = {}
    for q in questions:
        qtype = q["question_type"]
        if qtype == "number":
            answers[q["id"]] = 5000
        elif qtype == "boolean":
            answers[q["id"]] = True
        elif qtype == "date":
            answers[q["id"]] = "2027-01-15"
        elif qtype in {"single_choice", "multiple_choice"}:
            opts = q.get("options") or []
            if opts:
                answers[q["id"]] = {"selected": [opts[0]["id"]]}
            elif q.get("validation_config", {}).get("allow_unsure"):
                answers[q["id"]] = {"selected": ["__unsure__"]}
        else:
            answers[q["id"]] = "USD 5000"
    return answers


def test_project_generate_and_publish_atomic():
    engine = _setup_client()
    try:
        with TestClient(app) as client:
            assert client.post("/auth/signup", json={"email": "proj@example.com", "password": "Password123!"}).status_code == 201
            p_id = client.post("/api/v1/projects", json={"name": "Pulse", "project_type": "software"}).json()["id"]
            chat_id = client.post(f"/api/v1/projects/{p_id}/chats", json={"title": "Init"}).json()["id"]
            run_id = client.post(
                f"/api/v1/projects/{p_id}/chats/{chat_id}/analyses",
                json={"text": "Build a scheduling platform for small businesses with online booking."},
            ).json()["id"]

            res = client.post(
                f"/api/v1/clarification-form/projects/{p_id}/generate-and-publish",
                json={
                    "source_type": "analysis_run",
                    "analysis_run_id": run_id,
                    "title": "Pulse Clarification",
                    "max_submissions": 1,
                },
            )
            assert res.status_code == 201
            body = res.json()
            assert body["status"] == "published"
            assert body["project_id"] == p_id
            assert body["public_token"]
            assert len(body["questions"]) >= 1
            assert "public_token_digest" not in body

            # Raw token is never stored; digest matches SHA-256
            raw = body["public_token"]
            with Session(engine) as db:
                stored = db.get(ClarificationForm, body["id"])
                assert stored is not None
                assert stored.public_token_digest == hashlib.sha256(raw.encode()).hexdigest()
                assert stored.public_token_digest != raw

            # Stale ledger fingerprint blocks generation and leaves no extra form
            stale = client.post(
                f"/api/v1/clarification-form/projects/{p_id}/generate-and-publish",
                json={
                    "source_type": "analysis_run",
                    "analysis_run_id": run_id,
                    "title": "Stale Attempt",
                    "expected_ledger_fingerprint": "wrong-fingerprint",
                },
            )
            assert stale.status_code == 409
            with Session(engine) as db:
                count = db.scalar(select(func.count()).select_from(ClarificationForm))
                assert count == 1

            # Public client can read and submit without auth
            with TestClient(app) as anon:
                pub = anon.get(f"/api/v1/clarification-form/{raw}")
                assert pub.status_code == 200
                answers = _sample_answers(pub.json()["questions"])
                sub = anon.post(
                    f"/api/v1/clarification-form/{raw}/submit",
                    json={"answers": answers, "respondent_name": "Client A"},
                )
                assert sub.status_code == 201, sub.text

                # Submission limit enforced
                sub2 = anon.post(
                    f"/api/v1/clarification-form/{raw}/submit",
                    json={"answers": answers, "respondent_name": "Client B"},
                )
                assert sub2.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_standalone_generate_and_publish_and_security():
    engine = _setup_client()
    try:
        with TestClient(app) as owner, TestClient(app) as other, TestClient(app) as anon:
            assert owner.post("/auth/signup", json={"email": "owner@example.com", "password": "Password123!"}).status_code == 201
            assert other.post("/auth/signup", json={"email": "other@example.com", "password": "Password123!"}).status_code == 201
            me = owner.get("/auth/me").json()
            chat_id, run_id = _create_standalone_run(owner, "Client Call")
            other_chat_id, other_run_id = _create_standalone_run(other, "Other Call")

            # Cross-user cannot generate from owner's chat
            assert other.post(
                f"/api/v1/clarification-form/chats/{chat_id}/generate-and-publish",
                json={"source_type": "analysis_run", "analysis_run_id": run_id, "title": "Steal"},
            ).status_code == 404

            # Cross-chat analysis run rejected
            assert owner.post(
                f"/api/v1/clarification-form/chats/{chat_id}/generate-and-publish",
                json={"source_type": "analysis_run", "analysis_run_id": other_run_id, "title": "Wrong Run"},
            ).status_code == 404

            # Expired form rejected and rolled back cleanly
            past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
            assert owner.post(
                f"/api/v1/clarification-form/chats/{chat_id}/generate-and-publish",
                json={
                    "source_type": "analysis_run",
                    "analysis_run_id": run_id,
                    "title": "Expired",
                    "expires_at": past,
                },
            ).status_code == 422
            with Session(engine) as db:
                assert db.scalar(select(func.count()).select_from(ClarificationForm)) == 0

            # Successful standalone generate-and-publish
            res = owner.post(
                f"/api/v1/clarification-form/chats/{chat_id}/generate-and-publish",
                json={
                    "source_type": "analysis_run",
                    "analysis_run_id": run_id,
                    "title": "Standalone Form",
                    "max_submissions": 2,
                },
            )
            assert res.status_code == 201
            form = res.json()
            assert form["project_id"] is None
            assert form["chat_id"] == chat_id
            assert form["status"] == "published"
            raw = form["public_token"]

            with Session(engine) as db:
                stored = db.get(ClarificationForm, form["id"])
                assert stored is not None
                assert stored.project_id is None
                assert stored.chat_id == chat_id
                assert stored.created_by_user_id == me["user"]["id"]
                assert stored.public_token_digest == hashlib.sha256(raw.encode()).hexdigest()

            # Other user cannot list or access owner's standalone form
            assert other.get(f"/api/v1/clarification-form/manage/{form['id']}").status_code == 404
            assert other.get(f"/api/v1/clarification-form/chats/{chat_id}").status_code == 404
            assert len(owner.get(f"/api/v1/clarification-form/chats/{chat_id}").json()) == 1
            assert other.get(f"/api/v1/clarification-form/chats/{other_chat_id}").json() == []

            # Anonymous client submits without auth
            pub = anon.get(f"/api/v1/clarification-form/{raw}")
            assert pub.status_code == 200
            answers = _sample_answers(pub.json()["questions"])
            sub = anon.post(
                f"/api/v1/clarification-form/{raw}/submit",
                json={"answers": answers, "respondent_name": "Anon Client"},
            )
            assert sub.status_code == 201, sub.text
            sub_id = sub.json()["id"]

            # Owner can review submission, but cannot apply standalone to project ledger
            rev = owner.patch(
                f"/api/v1/clarification-form/manage/{form['id']}/submissions/{sub_id}/review",
                json={"review_status": "reviewed", "developer_note": "Looks clear"},
            )
            assert rev.status_code == 200
            assert rev.json()["review_status"] == "reviewed"
            assert owner.post(
                f"/api/v1/clarification-form/manage/{form['id']}/submissions/{sub_id}/apply-preview",
                json={},
            ).status_code == 409

            # Token rotation invalidates old link
            rot = owner.post(f"/api/v1/clarification-form/manage/{form['id']}/rotate-token")
            assert rot.status_code == 200
            new_raw = rot.json()["public_token"]
            assert anon.get(f"/api/v1/clarification-form/{raw}").status_code == 404
            assert anon.get(f"/api/v1/clarification-form/{new_raw}").status_code == 200

            # Revoke invalidates new link
            assert owner.post(f"/api/v1/clarification-form/manage/{form['id']}/revoke").status_code == 200
            assert anon.get(f"/api/v1/clarification-form/{new_raw}").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_standalone_manual_create_and_duplicate_preserve_chat_id():
    engine = _setup_client()
    try:
        with TestClient(app) as client:
            assert client.post("/auth/signup", json={"email": "manual@example.com", "password": "Password123!"}).status_code == 201
            chat_id, _ = _create_standalone_run(client, "Manual Chat")

            created = client.post(
                "/api/v1/clarification-form",
                json={
                    "chat_id": chat_id,
                    "title": "Manual Standalone Form",
                    "questions": [
                        {
                            "question_text": "What is your launch date?",
                            "question_type": "date",
                            "required": True,
                            "display_order": 1,
                            "options": [],
                            "validation_config": {},
                        }
                    ],
                },
            )
            assert created.status_code == 201
            assert created.json()["project_id"] is None
            assert created.json()["chat_id"] == chat_id

            dup = client.post(f"/api/v1/clarification-form/manage/{created.json()['id']}/duplicate")
            assert dup.status_code == 201
            assert dup.json()["project_id"] is None
            assert dup.json()["chat_id"] == chat_id

            # Both project_id and chat_id rejected
            bad = client.post(
                "/api/v1/clarification-form",
                json={"project_id": "p1", "chat_id": chat_id, "title": "Invalid"},
            )
            assert bad.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_empty_suggestions_do_not_create_form():
    from app.models import AnalysisRun

    engine = _setup_client(with_questions=False)
    try:
        with TestClient(app) as client:
            assert client.post("/auth/signup", json={"email": "empty@example.com", "password": "Password123!"}).status_code == 201
            chat_id, run_id = _create_standalone_run(client, "No Questions Chat")
            with Session(engine) as db:
                run = db.get(AnalysisRun, run_id)
                assert run is not None
                payload = dict(run.response_json)
                payload["questions"] = []
                run.response_json = payload
                db.commit()
            res = client.post(
                f"/api/v1/clarification-form/chats/{chat_id}/generate-and-publish",
                json={"source_type": "analysis_run", "analysis_run_id": run_id, "title": "Empty Form"},
            )
            assert res.status_code == 422
            with Session(engine) as db:
                assert db.scalar(select(func.count()).select_from(ClarificationForm)) == 0
    finally:
        app.dependency_overrides.clear()
