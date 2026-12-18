import asyncio
import json

from app.analysis.clarification_integration import deduplicate_semantically, final_questions
from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.ledger import AtomicExtraction, build_ledger
from app.analysis.pipeline import analyze
from app.analysis.project_ledger import ProjectRequirementRecord, project_outputs
from app.analysis.question_specs import (
    enrich_project_questions_batch,
    ensure_question_answer_spec,
    infer_deterministic_answer_spec,
    validate_answer_spec,
)
from app.analysis.questions import generate_questions
from app.analysis.reconciliation import reconcile
from app.analysis.segments import segment_source
from app.schemas import (
    ClarificationAnswerSpec,
    ClarificationOptionSpec,
    ClarificationQuestion,
    ClarificationValidationSpec,
    ClientInput,
    ExtractedRequirement,
    RequirementCategory,
    RequirementStatus,
    VerificationReport,
)


def test_historical_clarification_question_without_answer_spec():
    raw = {
        "id": "q1",
        "question": "What is the exact delivery date?",
        "priority": 1,
        "requirement_ids": ["r1"],
        "reason": "Missing deadline",
        "ambiguity": "missing",
        "blocking": True,
        "suggested_format": "YYYY-MM-DD",
    }
    q = ClarificationQuestion.model_validate(raw)
    assert q.answer_spec is None


def test_deterministic_all_seven_question_types():
    deadline_req = ExtractedRequirement(
        id="r1",
        category=RequirementCategory.DEADLINE,
        statement="The delivery deadline has not been specified.",
        status=RequirementStatus.MISSING,
        confidence=1.0,
        evidence=[],
    )
    deadline_q = ClarificationQuestion(
        id="q1",
        question="What is the exact delivery date, including the year?",
        priority=1,
        requirement_ids=["r1"],
    )
    assert infer_deterministic_answer_spec(deadline_q, [deadline_req]).question_type == "date"

    known_budget = ClarificationQuestion(id="q2", question="What is the maximum budget in INR?", priority=1)
    budget_spec = infer_deterministic_answer_spec(known_budget)
    assert budget_spec.question_type == "number"
    assert budget_spec.validation_config.unit == "INR"
    assert budget_spec.validation_config.minimum == 0

    unknown_budget = ClarificationQuestion(id="q3", question="What is the budget for this work?", priority=1)
    assert infer_deterministic_answer_spec(unknown_budget).question_type == "short_text"

    range_budget = ClarificationQuestion(id="q3b", question="What is your USD budget range?", priority=1)
    assert infer_deterministic_answer_spec(range_budget).question_type == "short_text"

    qty_q = ClarificationQuestion(id="q4", question="How many pages are needed?", priority=2)
    qty_spec = infer_deterministic_answer_spec(qty_q)
    assert qty_spec.question_type == "number"
    assert qty_spec.validation_config.unit == "pages"

    bool_q = ClarificationQuestion(id="q5", question="Is guest checkout required?", priority=2)
    assert infer_deterministic_answer_spec(bool_q).question_type == "boolean"

    rules_q = ClarificationQuestion(
        id="q6",
        question="Can customers cancel or reschedule bookings, and under what rules?",
        priority=2,
    )
    assert infer_deterministic_answer_spec(rules_q).question_type == "long_text"

    auth_q = ClarificationQuestion(id="q7", question="Which authentication method should be supported?", priority=1)
    auth_spec = infer_deterministic_answer_spec(auth_q)
    assert auth_spec.question_type == "single_choice"
    assert auth_spec.validation_config.allow_other is True
    assert auth_spec.validation_config.allow_unsure is True
    assert len(auth_spec.options) >= 2

    pay_q = ClarificationQuestion(id="q8", question="Which payment methods are required?", priority=1)
    pay_spec = infer_deterministic_answer_spec(pay_q)
    assert pay_spec.question_type == "multiple_choice"
    assert pay_spec.validation_config.allow_other is True
    assert pay_spec.validation_config.allow_unsure is True


def test_malformed_answer_spec_falls_back_without_invalidating_extraction():
    segments = segment_source("Build a customer portal.", "client_request")
    raw_extraction = {
        "title": "Test brief",
        "objective": "Build portal",
        "requirements": [
            {
                "id": "r1",
                "statement": "Build a customer portal.",
                "category": "deliverable",
                "status": "confirmed",
                "modality": "required",
                "polarity": "positive",
                "evidence_ids": [segments[0].id],
            }
        ],
        "questions": [
            {
                "id": "q1",
                "question": "Which payment methods are required?",
                "priority": 1,
                "requirement_ids": ["r1"],
                "answer_spec": {
                    "question_type": "single_choice",
                    "options": [{"id": "__other__", "label": "Invalid reserved id"}],
                },
            },
            {
                "id": "q2",
                "question": "Describe the visual design preferences.",
                "priority": 2,
                "requirement_ids": ["r1"],
                "answer_spec": {
                    "question_type": "single_choice",
                    "options": [
                        {"id": "a", "label": "Same"},
                        {"id": "b", "label": "same"},
                    ],
                },
            },
        ],
    }
    extraction = AtomicExtraction.model_validate_json(json.dumps(raw_extraction))
    assert len(extraction.requirements) == 1
    assert extraction.questions[0].answer_spec is None

    ledger, warnings = build_ledger(extraction, segments)
    assert len(ledger.requirements) == 1
    assert len(ledger.questions) == 2
    assert ledger.questions[1].answer_spec.question_type == "long_text"
    assert not any("Clarification q" in w for w in warnings)

    # Direct validation fallback for invalid config
    fallback = validate_answer_spec(
        ClarificationAnswerSpec(
            question_type="number",
            validation_config=ClarificationValidationSpec(minimum=100, maximum=10),
        ),
        "What is the maximum budget?",
    )
    assert fallback.question_type in {"short_text", "long_text"}


def test_final_questions_dedup_and_reconciliation_preserve_answer_specs():
    req = ExtractedRequirement(
        id="r1",
        category=RequirementCategory.FEATURE,
        statement="Support authentication.",
        status=RequirementStatus.UNCLEAR,
        confidence=0.8,
        evidence=[{"source_id": "client_request", "quote": "Support authentication.", "start": 0, "end": 23}],
        modality="required",
        polarity="positive",
        evidence_ids=["s1"],
    )
    spec = ClarificationAnswerSpec(
        question_type="single_choice",
        options=[
            ClarificationOptionSpec(id="email", label="Email and password"),
            ClarificationOptionSpec(id="sso", label="SSO"),
        ],
        validation_config=ClarificationValidationSpec(allow_other=True, allow_unsure=True),
    )
    q = ClarificationQuestion(
        id="q1",
        question="Which authentication method should be supported?",
        priority=1,
        requirement_ids=["r1"],
        ambiguity="unclear",
        blocking=True,
        answer_spec=spec,
    )
    merged = final_questions([req], [q], VerificationReport())
    assert merged[0].answer_spec == spec

    deduped = asyncio.run(deduplicate_semantically(merged, None, 1.0))
    assert deduped[0].answer_spec == spec

    # Project outputs generate valid answer specs without Gemini calls
    record = ProjectRequirementRecord(
        stable_id="st-1",
        requirement=req.model_copy(update={"stable_id": "st-1"}),
        lifecycle="review",
        review_reason="Potential scope change",
    )
    outputs = project_outputs("p1", "Demo", "software", [record.model_dump(mode="json")])
    assert outputs["questions"]
    for pq in outputs["questions"]:
        assert pq["answer_spec"] is not None
        assert pq["answer_spec"]["question_type"] in {
            "single_choice",
            "multiple_choice",
            "short_text",
            "long_text",
            "number",
            "date",
            "boolean",
        }


def test_mock_provider_and_batch_enrichment_fallback():
    res = asyncio.run(analyze(ClientInput(text="Build an e-commerce website."), MockGeminiProvider()))
    for q in res.questions:
        assert q.answer_spec is not None

    q_list = generate_questions(
        [
            ExtractedRequirement(
                id="r1",
                category=RequirementCategory.DEADLINE,
                statement="The delivery deadline has not been specified.",
                status=RequirementStatus.MISSING,
                confidence=1.0,
                evidence=[],
            )
        ]
    )
    assert q_list[0].answer_spec.question_type == "date"

    class _FakeEnrichProvider:
        calls = 0

        async def suggest_answer_specs(self, questions):
            self.calls += 1
            return {
                questions[0].id: {
                    "question_type": "date",
                    "validation_config": {},
                }
            }

    provider = _FakeEnrichProvider()
    enriched = asyncio.run(enrich_project_questions_batch(q_list, provider=provider))
    assert provider.calls == 1
    assert enriched[0].id == q_list[0].id
    assert enriched[0].requirement_ids == q_list[0].requirement_ids
    assert enriched[0].answer_spec.question_type == "date"
