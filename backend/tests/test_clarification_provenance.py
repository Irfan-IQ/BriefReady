import asyncio
from datetime import datetime, timezone

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.pipeline import analyze
from app.analysis.project_ledger import ProjectRequirementRecord
from app.clarification_form_integration import (
    PROVENANCE_METADATA_KEY,
    attach_provenance,
    build_question_provenance,
    check_provenance_freshness,
    get_question_provenance,
    mark_provenance_on_edit,
    sanitize_provenance_for_duplicate,
    strip_untrusted_provenance,
)
from app.models import ClarificationForm, ClarificationFormQuestion, Project, User
from app.schemas import (
    ClarificationQuestion,
    ClientInput,
    ExtractedRequirement,
    RequirementCategory,
    RequirementStatus,
)


def _record(stable_id: str, statement: str, lifecycle: str = "active", superseded_by: str | None = None) -> dict:
    req = ExtractedRequirement(
        id=stable_id,
        stable_id=stable_id,
        category=RequirementCategory.CONSTRAINT,
        statement=statement,
        status=RequirementStatus.MISSING if lifecycle == "review" else RequirementStatus.CONFIRMED,
        confidence=0.9,
        evidence=[] if lifecycle == "review" else [{"source_id": "client_request", "quote": statement, "start": 0, "end": len(statement)}],
        modality="required",
        polarity="positive",
    )
    return ProjectRequirementRecord(
        stable_id=stable_id,
        requirement=req,
        lifecycle=lifecycle,
        superseded_by=superseded_by,
        history=[{"analysis_id": "a1", "requirement_id": stable_id, "statement": statement, "status": req.status.value, "evidence": [], "change": "new"}],
    ).model_dump(mode="json")


def test_provenance_local_stable_superseded_rejected_and_legacy(brief_response):
    ledger = [
        _record("st-old", "Budget missing.", lifecycle="superseded", superseded_by="st-new"),
        _record("st-new", "Max budget is USD 10000.", lifecycle="active"),
        _record("st-rej", "Rejected scope.", lifecycle="rejected"),
    ]
    base_response = brief_response("Build a website.")
    r1 = base_response.requirements[0].model_copy(update={"id": "local-1", "stable_id": "st-old"})
    r2 = base_response.requirements[0].model_copy(update={"id": "local-legacy", "stable_id": None})
    r3 = base_response.requirements[0].model_copy(update={"id": "local-rej", "stable_id": "st-rej"})
    run_resp = base_response.model_copy(update={"requirements": [r1, r2, r3]})

    # Remapped superseded -> st-new
    q_remap = ClarificationQuestion(id="q1", question="Confirm budget?", priority=1, requirement_ids=["local-1"])
    prov_remap = build_question_provenance(
        project_id="p1",
        source_type="analysis_run",
        question=q_remap,
        ledger_snapshot=ledger,
        analysis_run_id="run-1",
        analysis_response=run_resp,
    )
    assert prov_remap.stable_requirement_ids == ["st-new"]
    assert prov_remap.linkage_status == "verified"

    # Rejected requirement -> stale
    q_rej = ClarificationQuestion(id="q2", question="Keep rejected?", priority=1, requirement_ids=["local-rej"])
    prov_rej = build_question_provenance(
        project_id="p1",
        source_type="analysis_run",
        question=q_rej,
        ledger_snapshot=ledger,
        analysis_run_id="run-1",
        analysis_response=run_resp,
    )
    assert prov_rej.linkage_status == "stale"

    # Legacy run without stable_id -> stale/no automatic linking
    q_leg = ClarificationQuestion(id="q3", question="Legacy?", priority=1, requirement_ids=["local-legacy"])
    prov_leg = build_question_provenance(
        project_id="p1",
        source_type="analysis_run",
        question=q_leg,
        ledger_snapshot=ledger,
        analysis_run_id="run-1",
        analysis_response=run_resp,
    )
    assert prov_leg.stable_requirement_ids == []
    assert prov_leg.linkage_status == "stale"

    # Unknown requirement reference
    q_unk = ClarificationQuestion(id="q4", question="Unknown?", priority=1, requirement_ids=["nonexistent"])
    prov_unk = build_question_provenance(
        project_id="p1",
        source_type="project_ledger",
        question=q_unk,
        ledger_snapshot=ledger,
    )
    assert prov_unk.linkage_status == "stale"

    # Unlinked coverage question
    q_unlinked = ClarificationQuestion(id="q5", question="Include blog?", priority=2, requirement_ids=[])
    prov_unlinked = build_question_provenance(
        project_id="p1",
        source_type="project_ledger",
        question=q_unlinked,
        ledger_snapshot=ledger,
    )
    assert prov_unlinked.linkage_status == "unlinked"
    assert prov_unlinked.stable_requirement_ids == []


def test_edit_invalidation_duplicate_sanitization_and_freshness():
    ledger = [_record("st-1", "Deadline missing.", lifecycle="review")]
    q = ClarificationQuestion(id="q1", question="What is the exact delivery date?", priority=1, requirement_ids=["st-1"])
    prov = build_question_provenance(
        project_id="p1",
        source_type="project_ledger",
        question=q,
        ledger_snapshot=ledger,
        question_snapshot={"question_text": q.question, "question_type": "date", "options": []},
    )
    meta = attach_provenance({"custom": "ok"}, prov)
    fresh, warnings = check_provenance_freshness(prov, ledger)
    assert fresh is True
    assert warnings == []

    # Substantive edit marks needs_review while preserving original_snapshot
    edited_meta = mark_provenance_on_edit(
        meta,
        old_text="What is the exact delivery date?",
        new_text="What is the preferred launch month?",
        old_type="date",
        new_type="short_text",
        old_options=[],
        new_options=[],
    )
    edited_prov = get_question_provenance(edited_meta)
    assert edited_prov is not None
    assert edited_prov.linkage_status == "needs_review"
    assert edited_prov.original_snapshot["question_text"] == "What is the exact delivery date?"

    # Duplicate marks needs_review
    dup_meta = sanitize_provenance_for_duplicate(meta)
    assert get_question_provenance(dup_meta).linkage_status == "needs_review"

    # Forged provenance stripped
    stripped = strip_untrusted_provenance({PROVENANCE_METADATA_KEY: {"stable_requirement_ids": ["forged"]}, "safe": 1})
    assert PROVENANCE_METADATA_KEY not in stripped
    assert stripped["safe"] == 1


def test_forged_metadata_and_public_filtering_via_api():
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.db import Base, get_db
    from app.main import app

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            reg = client.post("/auth/signup", json={"email": "prov@example.com", "password": "Password123!"})
            assert reg.status_code in {200, 201}
            proj_resp = client.post("/api/v1/projects", json={"name": "Prov Project", "project_type": "software"})
            assert proj_resp.status_code == 201
            project_id = proj_resp.json()["id"]

            forged_meta = {
                PROVENANCE_METADATA_KEY: {"stable_requirement_ids": ["forged-id"], "linkage_status": "verified"},
                "note": "keep",
            }
            form_resp = client.post(
                "/api/v1/clarification-form",
                json={
                    "project_id": project_id,
                    "title": "Manual Form",
                    "source_metadata": forged_meta,
                    "questions": [
                        {
                            "question_text": "What is the budget?",
                            "question_type": "short_text",
                            "display_order": 1,
                            "source_metadata": forged_meta,
                        }
                    ],
                },
            )
            assert form_resp.status_code == 201
            q_data = form_resp.json()["questions"][0]
            assert PROVENANCE_METADATA_KEY not in q_data["source_metadata"]
            assert q_data["source_metadata"]["note"] == "keep"

            pub_resp = client.post(f"/api/v1/clarification-form/manage/{form_resp.json()['id']}/publish")
            assert pub_resp.status_code == 200
            token = pub_resp.json()["public_token"]

            public_form = client.get(f"/api/v1/clarification-form/{token}")
            assert public_form.status_code == 200
            pub_q = public_form.json()["questions"][0]
            assert "source_metadata" not in pub_q
            assert "stable_requirement_ids" not in pub_q
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
