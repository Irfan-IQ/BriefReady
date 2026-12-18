import numpy as np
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


def test_complete_api_workflow_security_and_compatibility(monkeypatch):
    class _FakeEmbedder:
        async def embed(self, texts, deadline):
            return np.ones((len(texts), 4), dtype=np.float32)

    class _FakeNLI:
        async def predict(self, pairs, deadline):
            return [{"entailment": 0.9, "contradiction": 0.02, "neutral": 0.08} for _ in pairs]

    monkeypatch.setattr("app.analysis.pipeline.get_semantic_models", lambda _s: (_FakeEmbedder(), _FakeNLI()))
    monkeypatch.setattr("app.analysis.semantic_runtime.get_semantic_models", lambda _s: (_FakeEmbedder(), _FakeNLI()))

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as db:
            yield db

    initial_text = "Build an e-commerce website with a product catalogue."
    initial_segs = segment_source(initial_text, "client_request")
    initial_extraction = AtomicExtraction(
        title="Shop",
        objective="Build online shop",
        requirements=[
            AtomicRequirement(
                id="r1",
                statement="Build an e-commerce website with a product catalogue.",
                category=RequirementCategory.DELIVERABLE,
                status=RequirementStatus.CONFIRMED,
                modality=Modality.REQUIRED,
                polarity="positive",
                evidence_ids=[initial_segs[0].id],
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
                reason="Missing budget",
                ambiguity="missing",
                blocking=True,
            )
        ],
    )
    clarification_extraction = AtomicExtraction(
        title="Budget Clarification",
        objective="Set budget",
        requirements=[
            AtomicRequirement(
                id="cr1",
                statement="The maximum budget is 50000 INR.",
                category=RequirementCategory.CONSTRAINT,
                status=RequirementStatus.CONFIRMED,
                modality=Modality.REQUIRED,
                polarity="positive",
                evidence_ids=["c1"],
            )
        ],
        questions=[],
    )
    state = {"phase": "initial"}

    class _DynamicProvider(MockGeminiProvider):
        async def extract(self, markdown: str, project_context: str = ""):
            self.extract_calls += 1
            return initial_extraction if state["phase"] == "initial" else clarification_extraction

    provider = _DynamicProvider()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_analysis_provider] = lambda: provider

    try:
        with TestClient(app) as client:
            assert client.post("/auth/signup", json={"email": "owner@example.com", "password": "Password123!"}).status_code == 201
            p_id = client.post("/api/v1/projects", json={"name": "Shop", "project_type": "software"}).json()["id"]
            c_id = client.post(f"/api/v1/projects/{p_id}/chats", json={"title": "Init"}).json()["id"]
            run_resp = client.post(f"/api/v1/projects/{p_id}/chats/{c_id}/analyses", json={"text": initial_text})
            assert run_resp.status_code == 201
            calls_after_initial = provider.extract_calls

            # Suggestions & Generate
            sugg = client.post(f"/api/v1/clarification-form/projects/{p_id}/suggestions", json={})
            assert sugg.status_code == 200
            fp = sugg.json()["ledger_fingerprint"]
            budget_sugg = next(
                item for item in sugg.json()["suggestions"] if "budget" in item["question_text"].casefold()
            )
            gen = client.post(
                f"/api/v1/clarification-form/projects/{p_id}/generate",
                json={
                    "title": "Budget Form",
                    "question_ids": [budget_sugg["source_question_id"]],
                    "expected_ledger_fingerprint": fp,
                },
            )
            assert gen.status_code == 201
            form_id = gen.json()["id"]
            q_id = gen.json()["questions"][0]["id"]

            pub = client.post(f"/api/v1/clarification-form/manage/{form_id}/publish")
            assert pub.status_code == 200
            token = pub.json()["public_token"]

            # Public GET & Submit (using a separate unauthenticated client)
            with TestClient(app) as anon:
                pub_form = anon.get(f"/api/v1/clarification-form/{token}")
                assert pub_form.status_code == 200
                assert "source_metadata" not in pub_form.json()["questions"][0]
                q_type = pub_form.json()["questions"][0]["question_type"]
                answer_val = 50000 if q_type == "number" else "50000 INR"
                sub_resp = anon.post(
                    f"/api/v1/clarification-form/{token}/submit",
                    json={"answers": {q_id: answer_val}, "idempotency_key": "client-sub-1"},
                )
                assert sub_resp.status_code == 201
                sub_id = sub_resp.json()["id"]
                # Public submission must not call Gemini/analyze
                assert provider.extract_calls == calls_after_initial
                # Anonymous user cannot access integration endpoints
                assert anon.post(f"/api/v1/clarification-form/projects/{p_id}/suggestions", json={}).status_code == 401
                assert anon.post(
                    f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/apply",
                    json={"question_ids": [q_id], "request_token": "t1"},
                ).status_code == 401

            # Apply before review -> 409
            unrev = client.post(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/apply",
                json={"question_ids": [q_id], "request_token": "t1"},
            )
            assert unrev.status_code == 409

            # Review submission
            rev = client.patch(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/review",
                json={"review_status": "reviewed", "developer_note": "Looks good"},
            )
            assert rev.status_code == 200

            # Apply-preview
            preview = client.post(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/apply-preview",
                json={"question_ids": [q_id]},
            )
            assert preview.status_code == 200
            assert preview.json()["eligible"] is True
            preview_fp = preview.json()["ledger_fingerprint"]

            # Stale expected_ledger_fingerprint -> 409
            stale = client.post(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/apply",
                json={"question_ids": [q_id], "request_token": "t-stale", "expected_ledger_fingerprint": "wrong"},
            )
            assert stale.status_code == 409

            # Apply
            state["phase"] = "clarification"
            applied = client.post(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/apply",
                json={"question_ids": [q_id], "request_token": "t1", "expected_ledger_fingerprint": preview_fp},
            )
            assert applied.status_code == 200
            body = applied.json()
            assert body["status"] == "completed"
            assert body["replayed"] is False
            assert len(body["requirements_resolved"]) == 1
            assert "50000 INR" in body["project_outputs"]["brief_markdown"]

            # Idempotent replay
            replay = client.post(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/apply",
                json={"question_ids": [q_id], "request_token": "t1"},
            )
            assert replay.status_code == 200
            assert replay.json()["replayed"] is True
            assert replay.json()["analysis_run_id"] == body["analysis_run_id"]

            # GET application status
            app_status = client.get(f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/application")
            assert app_status.status_code == 200
            assert app_status.json()["status"] == "completed"

            # Second user cannot access owner's project/form
            with TestClient(app) as other:
                assert other.post("/auth/signup", json={"email": "other@example.com", "password": "Password123!"}).status_code == 201
                assert other.post(f"/api/v1/clarification-form/projects/{p_id}/suggestions", json={}).status_code == 404
                assert other.get(f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/application").status_code == 404
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
