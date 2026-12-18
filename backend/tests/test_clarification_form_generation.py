from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.ledger import AtomicExtraction, AtomicRequirement, Modality
from app.analysis.segments import segment_source
from app.db import Base, get_db
from app.dependencies import get_analysis_provider
from app.main import app
from app.schemas import ClarificationQuestion, RequirementCategory, RequirementStatus


def _setup_client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as db:
            yield db

    text = "Build an e-commerce website with online ordering and product catalogue."
    segs = segment_source(text, "client_request")
    extraction = AtomicExtraction(
        title="E-Commerce Website",
        objective="Build an e-commerce website",
        requirements=[
            AtomicRequirement(
                id="r1",
                statement="Build an e-commerce website with product catalogue.",
                category=RequirementCategory.DELIVERABLE,
                status=RequirementStatus.CONFIRMED,
                modality=Modality.REQUIRED,
                polarity="positive",
                evidence_ids=[segs[0].id],
            ),
            AtomicRequirement(
                id="r2",
                statement="The budget has not been specified.",
                category=RequirementCategory.CONSTRAINT,
                status=RequirementStatus.MISSING,
                modality=Modality.UNDECIDED,
                polarity="positive",
                evidence_ids=[],
                gap_origin="inferred",
            ),
        ],
        questions=[
            ClarificationQuestion(
                id="q1",
                question="What is the maximum budget in INR?",
                priority=1,
                requirement_ids=["r2"],
                reason="No budget was provided.",
                ambiguity="missing",
                blocking=True,
            )
        ],
    )
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(extraction)
    return engine


def test_suggestions_and_draft_generation_from_project_and_run():
    engine = _setup_client()
    try:
        with TestClient(app) as client:
            assert client.post("/auth/signup", json={"email": "gen@example.com", "password": "Password123!"}).status_code == 201
            p1 = client.post("/api/v1/projects", json={"name": "E-Commerce", "project_type": "software"}).json()["id"]
            p2 = client.post("/api/v1/projects", json={"name": "Other", "project_type": "software"}).json()["id"]
            chat = client.post(f"/api/v1/projects/{p1}/chats", json={"title": "Initial"}).json()["id"]
            run = client.post(
                f"/api/v1/projects/{p1}/chats/{chat}/analyses",
                json={"text": "Build an e-commerce website with online ordering and product catalogue."},
            )
            assert run.status_code == 201
            run_id = run.json()["id"]

            # 1. Project ledger suggestions
            sugg = client.post(
                f"/api/v1/clarification-form/projects/{p1}/suggestions",
                json={"source_type": "project_ledger", "max_questions": 5},
            )
            assert sugg.status_code == 200
            data = sugg.json()
            assert data["project_id"] == p1
            assert data["ledger_fingerprint"]
            assert data["proposed_brief_summary"]
            assert 1 <= len(data["suggestions"]) <= 5
            first_q = data["suggestions"][0]
            assert first_q["provenance"]["source_type"] == "project_ledger"

            # 2. Blocking-only filter
            blocking = client.post(
                f"/api/v1/clarification-form/projects/{p1}/suggestions",
                json={"source_type": "project_ledger", "blocking_only": True},
            )
            assert blocking.status_code == 200
            assert all(item["blocking"] for item in blocking.json()["suggestions"])

            # 3. Analysis-run source and cross-project rejection
            run_sugg = client.post(
                f"/api/v1/clarification-form/projects/{p1}/suggestions",
                json={"source_type": "analysis_run", "analysis_run_id": run_id},
            )
            assert run_sugg.status_code == 200
            assert run_sugg.json()["analysis_run_id"] == run_id

            cross_run = client.post(
                f"/api/v1/clarification-form/projects/{p2}/suggestions",
                json={"source_type": "analysis_run", "analysis_run_id": run_id},
            )
            assert cross_run.status_code == 404

            # 4. Invalid question_ids rejected
            bad_ids = client.post(
                f"/api/v1/clarification-form/projects/{p1}/suggestions",
                json={"source_type": "project_ledger", "question_ids": ["nonexistent"]},
            )
            assert bad_ids.status_code == 422

            # 5. Stale fingerprint rejected on generate
            stale = client.post(
                f"/api/v1/clarification-form/projects/{p1}/generate",
                json={
                    "title": "Client Clarifications",
                    "question_ids": [first_q["source_question_id"]],
                    "expected_ledger_fingerprint": "wrong-fingerprint",
                },
            )
            assert stale.status_code == 409

            # 6. Empty project has no questions -> 422 on generate
            empty_gen = client.post(
                f"/api/v1/clarification-form/projects/{p2}/generate",
                json={"title": "Empty"},
            )
            assert empty_gen.status_code == 422

            # 7. Generate draft (not auto-published, brief_summary private unless supplied)
            gen = client.post(
                f"/api/v1/clarification-form/projects/{p1}/generate",
                json={
                    "title": "Client Clarifications",
                    "question_ids": [first_q["source_question_id"]],
                    "expected_ledger_fingerprint": data["ledger_fingerprint"],
                },
            )
            assert gen.status_code == 201
            form = gen.json()
            assert form["status"] == "draft"
            assert form["brief_summary"] == ""
            assert len(form["questions"]) == 1
            q_id = form["questions"][0]["id"]
            assert q_id != first_q["source_question_id"]

            # 8. Substantive edit marks needs_review and blocks publish until confirmed
            edited = client.patch(
                f"/api/v1/clarification-form/manage/{form['id']}/questions/{q_id}",
                json={"question_text": "Completely different question wording?"},
            )
            assert edited.status_code == 200
            pub_blocked = client.post(f"/api/v1/clarification-form/manage/{form['id']}/publish")
            assert pub_blocked.status_code == 409

            # 9. Confirm linkage then publish succeeds
            confirm = client.post(f"/api/v1/clarification-form/manage/{form['id']}/questions/{q_id}/confirm-linkage")
            assert confirm.status_code == 200
            pub_ok = client.post(f"/api/v1/clarification-form/manage/{form['id']}/publish")
            assert pub_ok.status_code == 200
            assert pub_ok.json()["public_token"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
