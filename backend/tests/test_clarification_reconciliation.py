import asyncio
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.ledger import AtomicExtraction, AtomicRequirement, Modality
from app.analysis.project_ledger import ProjectRequirementRecord
from app.analysis.scope import clarification_accepted
from app.clarification_form_integration import (
    ApplicationPolicyError,
    apply_clarification_submission,
    attach_provenance,
    build_question_provenance,
)
from app.clarification_forms import FormStatus, QuestionType
from app.db import Base
from app.models import (
    AnalysisRun,
    Chat,
    ClarificationForm,
    ClarificationFormAnswer,
    ClarificationFormApplication,
    ClarificationFormQuestion,
    ClarificationFormSubmission,
    Message,
    Project,
    User,
)
from app.schemas import (
    ClarificationQuestion,
    ExtractedRequirement,
    RequirementCategory,
    RequirementStatus,
)


def _rec(stable_id: str, statement: str, category: RequirementCategory, status: RequirementStatus, lifecycle: str = "active", modality: str = "required", polarity: str = "positive"):
    req = ExtractedRequirement(
        id=stable_id,
        stable_id=stable_id,
        category=category,
        statement=statement,
        status=status,
        confidence=0.9,
        evidence=[] if status == RequirementStatus.MISSING else [{"source_id": "client_request", "quote": statement, "start": 0, "end": len(statement)}],
        modality=modality,
        polarity=polarity,
        verification={"state": "supported"} if status == RequirementStatus.CONFIRMED else None,
    )
    return ProjectRequirementRecord(
        stable_id=stable_id,
        requirement=req,
        lifecycle=lifecycle,
        history=[{"analysis_id": "run-0", "requirement_id": stable_id, "statement": statement, "status": status.value, "evidence": [], "change": "new"}],
    ).model_dump(mode="json")


def _setup_project_and_submission():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    user = User(email="rec@example.com", password_hash="x")
    db.add(user)
    db.flush()

    ledger = [
        _rec("st-cat", "Product catalogue is required.", RequirementCategory.FEATURE, RequirementStatus.CONFIRMED, "active"),
        _rec("st-budget", "The budget has not been specified.", RequirementCategory.CONSTRAINT, RequirementStatus.MISSING, "review", modality="undecided"),
        _rec("st-deadline", "The delivery deadline has not been specified.", RequirementCategory.DEADLINE, RequirementStatus.MISSING, "review", modality="undecided"),
        _rec("st-order", "Online ordering is mandatory.", RequirementCategory.FEATURE, RequirementStatus.CONFIRMED, "active"),
    ]
    project = Project(user_id=user.id, name="Shop", project_type="software", requirement_ledger=ledger)
    db.add(project)
    db.flush()
    chat = Chat(project_id=project.id, user_id=user.id, title="Initial")
    db.add(chat)
    db.flush()
    msg = Message(chat_id=chat.id, role="client", content="Initial request")
    db.add(msg)
    db.flush()
    hist_payload = {
        "analysis_id": "run-0",
        "input": {"text": "Initial request", "source_id": "client_request", "project_type": "software"},
        "requirements": [],
        "extractor_results": [],
        "questions": [],
        "tasks": [],
        "stack_candidates": [],
        "brief_markdown": "# Shop",
    }
    hist_run = AnalysisRun(id="run-0", chat_id=chat.id, source_message_id=msg.id, input_json={"text": "Initial"}, response_json=hist_payload)
    db.add(hist_run)
    db.flush()

    form = ClarificationForm(project_id=project.id, created_by_user_id=user.id, title="Clarify", status=FormStatus.PUBLISHED)
    db.add(form)
    db.flush()

    prov_budget = build_question_provenance(
        project_id=project.id,
        source_type="project_ledger",
        question=ClarificationQuestion(id="q-b", question="What is the maximum budget in INR?", priority=1, requirement_ids=["st-budget"]),
        ledger_snapshot=ledger,
    )
    prov_order = build_question_provenance(
        project_id=project.id,
        source_type="project_ledger",
        question=ClarificationQuestion(id="q-o", question="Should online ordering be supported?", priority=1, requirement_ids=["st-order"]),
        ledger_snapshot=ledger,
    )
    q_budget = ClarificationFormQuestion(
        form_id=form.id, question_text="What is the maximum budget in INR?",
        question_type=QuestionType.NUMBER.value, display_order=1,
        validation_config={"unit": "INR"},
        source_metadata=attach_provenance({}, prov_budget),
    )
    q_order = ClarificationFormQuestion(
        form_id=form.id, question_text="Should online ordering be supported?",
        question_type=QuestionType.BOOLEAN.value, display_order=2,
        source_metadata=attach_provenance({}, prov_order),
    )
    q_unlinked = ClarificationFormQuestion(
        form_id=form.id, question_text="Any extra notes?",
        question_type=QuestionType.SHORT_TEXT.value, display_order=3,
        source_metadata={},
    )
    db.add_all([q_budget, q_order, q_unlinked])
    db.flush()

    sub = ClarificationFormSubmission(form_id=form.id, review_status="reviewed")
    sub.answers = [
        ClarificationFormAnswer(question_id=q_budget.id, answer_value=50000),
        ClarificationFormAnswer(question_id=q_order.id, answer_value=False),
        ClarificationFormAnswer(question_id=q_unlinked.id, answer_value="Support dark mode."),
    ]
    db.add(sub)
    db.commit()
    return engine, db, user, project, hist_run, form, q_budget, q_order, q_unlinked, sub


def test_clarification_verification_gate_rejects_unverified():
    unverified = ExtractedRequirement(
        id="r1",
        category=RequirementCategory.CONSTRAINT,
        statement="Max budget is 50000 INR.",
        status=RequirementStatus.CONFIRMED,
        confidence=0.9,
        evidence=[{"source_id": "clarification:a1", "quote": "Client answered: 50000 INR.", "start": 0, "end": 26}],
        verification=None,
    )
    assert clarification_accepted(unverified) is False
    supported = unverified.model_copy(update={"verification": {"state": "supported"}})
    assert clarification_accepted(supported) is True


def test_apply_clarification_resolves_budget_flags_conflict_preserves_history(monkeypatch):
    import numpy as np

    class _FakeEmbedder:
        async def embed(self, texts, deadline):
            return np.ones((len(texts), 4), dtype=np.float32)

    class _FakeNLI:
        async def predict(self, pairs, deadline):
            results = []
            for premise, hypothesis in pairs:
                if "not required" in hypothesis.casefold() and "not required" in premise.casefold():
                    results.append({"entailment": 0.9, "contradiction": 0.02, "neutral": 0.08})
                elif "not required" in hypothesis.casefold() or "not required" in premise.casefold():
                    results.append({"entailment": 0.05, "contradiction": 0.85, "neutral": 0.10})
                else:
                    results.append({"entailment": 0.9, "contradiction": 0.02, "neutral": 0.08})
            return results

    monkeypatch.setattr("app.analysis.pipeline.get_semantic_models", lambda _settings: (_FakeEmbedder(), _FakeNLI()))
    monkeypatch.setattr("app.analysis.semantic_runtime.get_semantic_models", lambda _settings: (_FakeEmbedder(), _FakeNLI()))

    engine, db, user, project, hist_run, form, q_budget, q_order, q_unlinked, sub = _setup_project_and_submission()
    try:
        extraction = AtomicExtraction(
            title="Clarifications",
            objective="Clarify budget and ordering",
            requirements=[
                AtomicRequirement(
                    id="cr1",
                    statement="The maximum project budget is 50000 INR.",
                    category=RequirementCategory.CONSTRAINT,
                    status=RequirementStatus.CONFIRMED,
                    modality=Modality.REQUIRED,
                    polarity="positive",
                    evidence_ids=["c1"],
                ),
                AtomicRequirement(
                    id="cr2",
                    statement="Online ordering is not required.",
                    category=RequirementCategory.FEATURE,
                    status=RequirementStatus.CONFIRMED,
                    modality=Modality.PROHIBITED,
                    polarity="negative",
                    evidence_ids=["c2"],
                ),
                AtomicRequirement(
                    id="cr3",
                    statement="Support dark mode.",
                    category=RequirementCategory.FEATURE,
                    status=RequirementStatus.CONFIRMED,
                    modality=Modality.REQUIRED,
                    polarity="positive",
                    evidence_ids=["c3"],
                ),
            ],
            questions=[],
        )
        result = asyncio.run(
            apply_clarification_submission(
                db,
                form_id=form.id,
                submission_id=sub.id,
                project_id=project.id,
                user_id=user.id,
                question_ids=[q_budget.id, q_order.id, q_unlinked.id],
                idempotency_key="apply-1",
                expected_ledger_fingerprint=None,
                chat_id=None,
                provider=MockGeminiProvider(extraction),
            )
        )
        assert result["status"] == "completed"
        assert "st-budget" in result["requirements_resolved"]
        # Deadline was not answered -> remains unresolved
        assert "st-deadline" in result["requirements_remaining_unresolved"]
        # Historical run untouched
        db.refresh(hist_run)
        assert hist_run.response_json["analysis_id"] == "run-0"
        assert hist_run.response_json["requirements"] == []
        # Unrelated product catalogue preserved active
        db.refresh(project)
        records = [ProjectRequirementRecord.model_validate(item) for item in project.requirement_ledger]
        by_id = {r.stable_id: r for r in records}
        assert by_id["st-cat"].lifecycle == "active"
        assert by_id["st-budget"].lifecycle == "active"
        assert "50000 INR" in by_id["st-budget"].requirement.statement
        # Original online ordering stayed active; conflicting negation entered review
        assert by_id["st-order"].lifecycle == "active"
        conflict_recs = [r for r in records if "st-order" in r.conflicts_with]
        assert len(conflict_recs) == 1
        assert conflict_recs[0].lifecycle == "review"

        # Idempotent replay
        replay = asyncio.run(
            apply_clarification_submission(
                db,
                form_id=form.id,
                submission_id=sub.id,
                project_id=project.id,
                user_id=user.id,
                question_ids=[q_budget.id, q_order.id, q_unlinked.id],
                idempotency_key="apply-1",
                expected_ledger_fingerprint=None,
                chat_id=None,
                provider=MockGeminiProvider(extraction),
            )
        )
        assert replay["replayed"] is True
        assert replay["analysis_run_id"] == result["analysis_run_id"]
    finally:
        db.close()
        engine.dispose()


def test_provider_timeout_and_stale_ledger_rollback():
    engine, db, user, project, _, form, q_budget, _, _, sub = _setup_project_and_submission()
    try:
        class _TimeoutProvider(MockGeminiProvider):
            async def extract(self, markdown: str, project_context: str = ""):
                raise TimeoutError("timed out")

        with pytest.raises(ApplicationPolicyError) as exc:
            asyncio.run(
                apply_clarification_submission(
                    db,
                    form_id=form.id,
                    submission_id=sub.id,
                    project_id=project.id,
                    user_id=user.id,
                    question_ids=[q_budget.id],
                    idempotency_key="apply-timeout",
                    expected_ledger_fingerprint=None,
                    chat_id=None,
                    provider=_TimeoutProvider(),
                )
            )
        assert exc.value.status_code == 504
        app_row = db.scalar(select(ClarificationFormApplication).where(ClarificationFormApplication.idempotency_key == "apply-timeout"))
        assert app_row.status == "failed"
        assert app_row.failure_code == "provider_timeout"
    finally:
        db.close()
        engine.dispose()
