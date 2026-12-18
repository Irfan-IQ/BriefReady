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
from app.schemas import (
    ClarificationAnswerSpec,
    ClarificationOptionSpec,
    ClarificationQuestion,
    ClarificationValidationSpec,
    RequirementCategory,
    RequirementStatus,
)


def test_full_20_step_e2e_clarification_workflow(monkeypatch):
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

    initial_text = (
        "Build an online store with a product catalogue and user authentication. "
        "Payment method is still undecided and guest checkout is undecided."
    )
    segs = segment_source(initial_text, "client_request")
    initial_extraction = AtomicExtraction(
        title="Online Store",
        objective="Build an online store",
        requirements=[
            AtomicRequirement(
                id="r1",
                statement="Product catalogue is required.",
                category=RequirementCategory.FEATURE,
                status=RequirementStatus.CONFIRMED,
                modality=Modality.REQUIRED,
                polarity="positive",
                evidence_ids=[segs[0].id],
            ),
            AtomicRequirement(
                id="r2",
                statement="User authentication is required.",
                category=RequirementCategory.FEATURE,
                status=RequirementStatus.CONFIRMED,
                modality=Modality.REQUIRED,
                polarity="positive",
                evidence_ids=[segs[0].id],
            ),
            AtomicRequirement(
                id="r3",
                statement="Payment method is unclear.",
                category=RequirementCategory.FEATURE,
                status=RequirementStatus.UNCLEAR,
                modality=Modality.UNDECIDED,
                polarity="positive",
                evidence_ids=[segs[1].id],
            ),
            AtomicRequirement(
                id="r4",
                statement="The budget has not been specified.",
                category=RequirementCategory.CONSTRAINT,
                status=RequirementStatus.MISSING,
                modality=Modality.UNDECIDED,
                polarity="positive",
                evidence_ids=[],
                gap_origin="inferred",
            ),
            AtomicRequirement(
                id="r5",
                statement="The delivery deadline has not been specified.",
                category=RequirementCategory.DEADLINE,
                status=RequirementStatus.MISSING,
                modality=Modality.UNDECIDED,
                polarity="positive",
                evidence_ids=[],
                gap_origin="inferred",
            ),
            AtomicRequirement(
                id="r6",
                statement="Guest checkout is undecided.",
                category=RequirementCategory.FEATURE,
                status=RequirementStatus.UNCLEAR,
                modality=Modality.UNDECIDED,
                polarity="positive",
                evidence_ids=[segs[1].id],
            ),
        ],
        questions=[
            ClarificationQuestion(
                id="q-pay",
                question="Which payment methods are required?",
                priority=1,
                requirement_ids=["r3"],
                ambiguity="unclear",
                blocking=True,
                answer_spec=ClarificationAnswerSpec(
                    question_type="multiple_choice",
                    options=[
                        ClarificationOptionSpec(id="upi", label="UPI"),
                        ClarificationOptionSpec(id="cards", label="Credit/debit cards"),
                    ],
                    validation_config=ClarificationValidationSpec(allow_other=True, allow_unsure=True),
                ),
            )
        ],
    )
    clarification_extraction = AtomicExtraction(
        title="Store Clarifications",
        objective="Resolve budget and deadline",
        requirements=[
            AtomicRequirement(
                id="cr1",
                statement="The maximum budget is 75000 INR.",
                category=RequirementCategory.CONSTRAINT,
                status=RequirementStatus.CONFIRMED,
                modality=Modality.REQUIRED,
                polarity="positive",
                evidence_ids=["c1"],
            ),
            AtomicRequirement(
                id="cr2",
                statement="The exact delivery date is 2027-06-01.",
                category=RequirementCategory.DEADLINE,
                status=RequirementStatus.CONFIRMED,
                modality=Modality.REQUIRED,
                polarity="positive",
                evidence_ids=["c2"],
            ),
        ],
        questions=[],
    )
    state = {"phase": "initial"}

    class _DynamicProvider(MockGeminiProvider):
        async def extract(self, markdown: str, project_context: str = ""):
            self.extract_calls += 1
            return initial_extraction if state["phase"] == "initial" else clarification_extraction

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_analysis_provider] = lambda: _DynamicProvider()

    try:
        with TestClient(app) as client:
            assert client.post("/auth/signup", json={"email": "e2e@example.com", "password": "Password123!"}).status_code == 201
            p_id = client.post("/api/v1/projects", json={"name": "Online Store", "project_type": "software"}).json()["id"]
            c_id = client.post(f"/api/v1/projects/{p_id}/chats", json={"title": "Initial"}).json()["id"]

            # 1-3: Initial Option B analysis, persistent project ledger, ranked questions
            run1 = client.post(f"/api/v1/projects/{p_id}/chats/{c_id}/analyses", json={"text": initial_text})
            assert run1.status_code == 201, run1.text
            versions_url = f"/api/v1/projects/{p_id}/versions"
            before_versions = client.get(versions_url).json()["items"]
            assert len(before_versions) == 1
            assert run1.status_code == 201
            ledger_before = client.get(f"/api/v1/projects/{p_id}/requirement-ledger").json()
            assert len(ledger_before["questions"]) >= 3

            # 4-5: Suggested structured question types & form draft generation
            sugg = client.post(f"/api/v1/clarification-form/projects/{p_id}/suggestions", json={}).json()
            budget_q = next(q for q in sugg["suggestions"] if "budget" in q["question_text"].casefold())
            deadline_q = next(q for q in sugg["suggestions"] if "delivery date" in q["question_text"].casefold())
            assert deadline_q["question_type"] == "date"

            gen = client.post(
                f"/api/v1/clarification-form/projects/{p_id}/generate",
                json={
                    "title": "Store Scope Clarifications",
                    "question_ids": [budget_q["source_question_id"], deadline_q["source_question_id"]],
                    "expected_ledger_fingerprint": sugg["ledger_fingerprint"],
                },
            )
            assert gen.status_code == 201
            form = gen.json()
            form_id = form["id"]
            q_budget_id, q_deadline_id = form["questions"][0]["id"], form["questions"][1]["id"]

            # 6: Developer edits description (non-substantive on questions) and reorders
            assert client.patch(
                f"/api/v1/clarification-form/manage/{form_id}",
                json={"description": "Please confirm budget and delivery date."},
            ).status_code == 200

            # 7: Publish
            pub = client.post(f"/api/v1/clarification-form/manage/{form_id}/publish")
            assert pub.status_code == 200
            token = pub.json()["public_token"]

            # 8-9: Anonymous public access & submission
            with TestClient(app) as anon:
                assert anon.get(f"/api/v1/clarification-form/{token}").status_code == 200
                b_type = form["questions"][0]["question_type"]
                sub = anon.post(
                    f"/api/v1/clarification-form/{token}/submit",
                    json={
                        "answers": {
                            q_budget_id: 75000 if b_type == "number" else "75000 INR",
                            q_deadline_id: "2027-06-01",
                        },
                        "idempotency_key": "e2e-sub-1",
                    },
                )
                assert sub.status_code == 201
                sub_id = sub.json()["id"]

            # 10: Developer review
            assert client.patch(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/review",
                json={"review_status": "reviewed"},
            ).status_code == 200

            # 11: Application preview
            preview = client.post(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/apply-preview",
                json={},
            ).json()
            assert preview["eligible"] is True

            # 12-19: Apply & verify updated ledger, brief, questions, downstream outputs
            state["phase"] = "clarification"
            applied = client.post(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/apply",
                json={
                    "question_ids": [q_budget_id, q_deadline_id],
                    "request_token": "e2e-apply-1",
                    "expected_ledger_fingerprint": preview["ledger_fingerprint"],
                },
            )
            assert applied.status_code == 200
            body = applied.json()
            assert len(body["requirements_resolved"]) == 2
            after_versions = client.get(versions_url).json()["items"]
            assert len(after_versions) == 2
            comparison = client.post(f"{versions_url}/compare", json={
                "base_version_id": before_versions[0]["id"],
                "target_version_id": after_versions[0]["id"],
                "include_graph": True,
            })
            assert comparison.status_code == 200, comparison.text
            assert comparison.json()["summary"]["clarified"] >= 1
            outputs = body["project_outputs"]
            assert "75000 INR" in outputs["brief_markdown"]
            assert "2027-06-01" in outputs["brief_markdown"]
            assert "Product catalogue is required." in outputs["brief_markdown"]
            assert "User authentication is required." in outputs["brief_markdown"]
            # Resolved budget/deadline questions removed; remaining unresolved questions retained
            remaining_texts = " ".join(q["question"].casefold() for q in outputs["questions"])
            assert "delivery date" not in remaining_texts
            assert len(outputs["tasks"]) >= 1
            assert len(outputs["stack_candidates"]) >= 1

            # 20: Idempotent replay without duplicated history
            replay = client.post(
                f"/api/v1/clarification-form/manage/{form_id}/submissions/{sub_id}/apply",
                json={"question_ids": [q_budget_id, q_deadline_id], "request_token": "e2e-apply-1"},
            )
            assert replay.status_code == 200
            assert replay.json()["replayed"] is True
            assert replay.json()["analysis_run_id"] == body["analysis_run_id"]
            assert len(client.get(versions_url).json()["items"]) == 2
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
