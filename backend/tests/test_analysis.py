import asyncio

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.analysis.comparison import compare_findings
from app.analysis.evidence import validate_evidence
from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.models import Finding, GeminiExtraction, NormalizedInput, Reconciliation, ReconciliationBatch
from app.analysis.normalization import normalize_plain_text
from app.analysis.pipeline import analyze
from app.analysis.regex_extractor import extract_regex
from app.analysis.spacy_extractor import extract_spacy
from app.main import app
from app.schemas import ClientInput, RequirementCategory, RequirementStatus


def finding(topic: str, value: str, quote: str, statement: str | None = None) -> Finding:
    return Finding(
        topic=topic, value=value, category=RequirementCategory.FEATURE,
        statement=statement or quote, evidence_quote=quote, confidence=0.9,
    )


def run(text: str, provider: MockGeminiProvider | None = None):
    provider = provider or MockGeminiProvider()
    return asyncio.run(analyze(ClientInput(text=text, project_type="software"), provider)), provider


def test_plain_text_normalization_preserves_offsets() -> None:
    text = "Build a site.\r\nKeep this exact phrase: **fast**."
    normalized = normalize_plain_text(ClientInput(text=text))
    assert normalized.markdown == text
    quote = "**fast**"
    evidence = validate_evidence(finding("speed", "required", quote), normalized)
    assert evidence is not None
    assert text[evidence.start:evidence.end] == quote


def test_analysis_uses_llm_title_and_falls_back_when_missing() -> None:
    response, _ = run("Build a bakery website with online ordering.", MockGeminiProvider(GeminiExtraction(title="Bakery ordering website")))
    assert response.chat_title == "Bakery ordering website"
    fallback, _ = run("Build a bakery website with online ordering.")
    assert fallback.chat_title == "Build a bakery website with online ordering"


def test_repeated_quote_can_keep_its_specific_source_offset() -> None:
    source = NormalizedInput("Add a menu. Add a menu.", "Add a menu. Add a menu.", "client_request")
    item = finding("menu", "required", "Add a menu")
    item.start = 12
    item.end = 22
    evidence = validate_evidence(item, source)
    assert evidence is not None and evidence.start == 12


def test_regex_extracts_explicit_constraints_without_nested_numbers() -> None:
    text = "Build 5 pages within 2 weeks for $5,000 by March 15, 2027."
    findings = extract_regex(text)
    quotes = {item.evidence_quote for item in findings}
    assert {"5 pages", "2 weeks", "$5,000", "March 15, 2027"} <= quotes
    assert "5" not in quotes and "2027" not in quotes


def test_unrelated_date_is_not_a_project_deadline() -> None:
    response, _ = run("Our founder was born on March 15, 1990. Build a website.")
    assert not any(item.category == RequirementCategory.DEADLINE and item.status == RequirementStatus.CONFIRMED for item in response.requirements)
    assert any(item.category == RequirementCategory.DEADLINE and item.status == RequirementStatus.MISSING for item in response.requirements)


def test_spacy_extracts_candidate_tasks_and_vague_constraints() -> None:
    result = extract_spacy("Build a modern website quickly.")
    assert any(verb == "build" for verb, _ in result.verb_object_pairs)
    assert result.candidate_tasks
    assert any(item.vague for item in result.findings)


def test_spacy_identifies_date_entity_and_explicit_constraint() -> None:
    result = extract_spacy("We must deliver 3 pages by March 15, 2027.")
    assert any(label == "DATE" for _, label in result.entities)
    assert any(item.category == RequirementCategory.CONSTRAINT for item in result.findings)
    assert any(verb == "deliver" for verb, _ in result.verb_object_pairs)


def test_vague_request_produces_questions_and_missing_has_no_evidence() -> None:
    response, provider = run("Build a modern website quickly.")
    assert provider.reconcile_calls == 0
    assert any(item.status == RequirementStatus.UNCLEAR for item in response.requirements)
    assert any(item.status == RequirementStatus.MISSING for item in response.requirements)
    assert all(not item.evidence for item in response.requirements if item.status == RequirementStatus.MISSING)
    assert response.questions
    assert "To be confirmed" in response.brief_markdown
    assert "build modern" not in response.brief_markdown.casefold()
    assert any("website" in item.statement.casefold() for item in response.requirements)


def test_explicit_constraints_keep_valid_evidence() -> None:
    text = "Build 5 pages within 2 weeks for $5,000 by March 15, 2027."
    response, provider = run(text)
    assert provider.reconcile_calls == 0
    assert any(item.status == RequirementStatus.CONFIRMED and "$5,000" in [e.quote for e in item.evidence] for item in response.requirements)
    for item in response.requirements:
        for evidence in item.evidence:
            assert text[evidence.start:evidence.end] == evidence.quote


def test_genuine_contradiction_uses_one_reconciliation_call() -> None:
    provider = MockGeminiProvider(reconciliation=ReconciliationBatch(conflicts=[
        Reconciliation(topic="budget", explanation="Two different budgets were stated.", question="Which budget is final?")
    ]))
    response, provider = run("Budget is $5,000. Budget is $7,000.", provider)
    assert provider.extract_calls == 1
    assert provider.reconcile_calls == 1
    conflict = next(item for item in response.requirements if item.statement.startswith("Conflicting statements about budget"))
    assert conflict.status == RequirementStatus.UNCLEAR
    assert {e.quote for e in conflict.evidence} == {"$5,000", "$7,000"}
    assert any(q.question == "Which budget is final?" for q in response.questions)


def test_budget_range_is_unclear_without_a_second_gemini_call() -> None:
    response, provider = run("Our budget is between $5,000 and $7,000.")
    assert provider.reconcile_calls == 0
    budget_items = [item for item in response.requirements if any("$" in evidence.quote for evidence in item.evidence)]
    assert budget_items
    assert all(item.status == RequirementStatus.UNCLEAR for item in budget_items)


def test_extractor_silence_is_not_a_disagreement() -> None:
    source = NormalizedInput("Include a contact page.", "Include a contact page.", "client_request")
    compared = compare_findings(source, {"gemini": [], "spacy": [finding("contact page", "required", "contact page")], "regex": []})
    assert compared.conflicts == []
    assert compared.requirements[0].status == RequirementStatus.CONFIRMED


def test_semantically_equivalent_topics_merge_without_conflict() -> None:
    source = NormalizedInput("Launch by June 5, 2027.", "Launch by June 5, 2027.", "client_request")
    compared = compare_findings(source, {
        "gemini": [finding("launch date", "June 5 2027", "June 5, 2027")],
        "spacy": [finding("deadline", "June 5, 2027", "June 5, 2027")],
        "regex": [],
    })
    assert compared.conflicts == []
    assert len(compared.requirements) == 1
    assert compared.requirements[0].status == RequirementStatus.CONFIRMED


def test_same_vague_phrase_is_deduplicated_across_extractors() -> None:
    source = NormalizedInput("Make it modern.", "Make it modern.", "client_request")
    gemini = Finding(topic="style", value="unspecified", category=RequirementCategory.CONSTRAINT,
                     statement="Modern style is unclear.", evidence_quote="modern", vague=True)
    spacy = Finding(topic="meaning:modern", value="unspecified", category=RequirementCategory.CONSTRAINT,
                    statement="The meaning of modern needs clarification.", evidence_quote="modern", vague=True)
    result = compare_findings(source, {"gemini": [gemini], "spacy": [spacy], "regex": []})
    assert len(result.requirements) == 1
    assert result.requirements[0].status == RequirementStatus.UNCLEAR


def test_opposed_feature_requirements_remain_unclear() -> None:
    text = "Include online payments. Do not include online payments."
    provider = MockGeminiProvider(GeminiExtraction(findings=[
        finding("online payments", "required", "Include online payments"),
        finding("online payments", "excluded", "Do not include online payments"),
    ]))
    response, provider = run(text, provider)
    assert provider.reconcile_calls == 1
    conflict = next(item for item in response.requirements if "Conflicting statements about online payments" in item.statement)
    assert conflict.status == RequirementStatus.UNCLEAR
    assert "Conflicting statements about online payments" in response.brief_markdown.split("## To be confirmed")[-1]


def test_mock_analysis_route_is_offline_and_matches_contract() -> None:
    response = TestClient(app).post("/api/v1/analyze", json={"text": "Build a modern website quickly.", "project_type": "software"})
    assert response.status_code == 200
    assert response.json()["input"]["text"] == "Build a modern website quickly."
    assert response.json()["extractor_results"]
    assert response.json()["questions"]


def test_hallucinated_evidence_is_rejected_and_never_confirmed() -> None:
    provider = MockGeminiProvider(GeminiExtraction(findings=[finding("payment", "required", "accept credit cards")]))
    response, provider = run("Build a website.", provider)
    assert provider.reconcile_calls == 0
    assert not any(item.statement == "accept credit cards" for item in response.requirements)
    assert any("quote absent" in warning for warning in response.extractor_results[0].warnings)
    assert any("failed evidence" in warning for warning in response.warnings)


def test_existing_quote_with_unsupported_gemini_claim_stays_unclear() -> None:
    provider = MockGeminiProvider(GeminiExtraction(findings=[finding("payment", "required", "Build a website", "Accept credit cards")]))
    response, _ = run("Build a website.", provider)
    assert not any(item.statement == "Accept credit cards" and item.status == RequirementStatus.CONFIRMED for item in response.requirements)


def test_gemini_only_explicit_supported_request_can_be_confirmed() -> None:
    text = "Please include customer testimonials."
    candidate = finding(
        "customer testimonials", "required", "Please include customer testimonials", "Include customer testimonials"
    )
    source = NormalizedInput(text, text, "client_request")
    compared = compare_findings(source, {"gemini": [candidate], "spacy": [], "regex": []})
    item = compared.requirements[0]
    assert item.status == RequirementStatus.CONFIRMED
    assert item.evidence[0].quote == "Please include customer testimonials"


def test_gemini_only_explicit_exclusion_can_be_confirmed() -> None:
    text = "Do not include online payments."
    candidate = finding(
        "online payments", "excluded", "Do not include online payments", "Exclude online payments"
    )
    compared = compare_findings(NormalizedInput(text, text, "client_request"), {"gemini": [candidate], "spacy": [], "regex": []})
    assert compared.requirements[0].status == RequirementStatus.CONFIRMED


def test_interpretation_opposite_to_quote_is_rejected_not_client_conflict() -> None:
    provider = MockGeminiProvider(GeminiExtraction(findings=[finding(
        "online payments", "required", "Do not include online payments", "Include online payments"
    )]))
    response, provider = run("Do not include online payments.", provider)
    assert provider.reconcile_calls == 0
    assert not any(item.status == RequirementStatus.CONFIRMED and item.statement == "Include online payments" for item in response.requirements)
    assert any("contradicts quoted wording" in message for message in response.extractor_results[0].warnings)


def test_reconciliation_can_correct_extractor_interpretation_but_not_client_contradiction() -> None:
    provider = MockGeminiProvider(
        GeminiExtraction(findings=[finding("website", "optional", "Build a website", "Build a website")]),
        ReconciliationBatch(conflicts=[Reconciliation(
            topic="website", explanation="Optional was a misread.", question="Should we build the website?",
            resolution="prefer_supported", selected_quote="Build a website",
        )]),
    )
    response, provider = run("Build a website.", provider)
    assert provider.reconcile_calls == 1
    assert any(item.statement == "build website." and item.status == RequirementStatus.CONFIRMED for item in response.requirements)
    assert not any("Should we build the website?" in item.question for item in response.questions)

    contradiction = MockGeminiProvider(reconciliation=ReconciliationBatch(conflicts=[Reconciliation(
        topic="budget", explanation="Two budgets are stated.", question="Which budget is final?",
        resolution="prefer_supported", selected_quote="$5,000",
    )]))
    result, contradiction = run("Budget is $5,000. Budget is $7,000.", contradiction)
    assert contradiction.reconcile_calls == 1
    assert any(item.statement == "Conflicting statements about budget." and item.status == RequirementStatus.UNCLEAR for item in result.requirements)


def test_mock_or_failed_extractor_is_explicitly_degraded(monkeypatch) -> None:
    response, _ = run("Build a website.")
    assert response.analysis_status == "degraded"
    assert any("mocked" in warning for warning in response.warnings)

    import app.analysis.pipeline as pipeline

    def fail_regex(_: str):
        raise RuntimeError("synthetic extractor failure")

    monkeypatch.setattr(pipeline, "extract_regex", fail_regex)
    failed, _ = run("Build a website.")
    assert failed.analysis_status == "degraded"
    assert any("Extractor failed" in warning for result in failed.extractor_results for warning in result.warnings)
    assert any("failed" in warning for warning in failed.warnings)


def test_context_specific_missing_decisions_and_relevant_questions() -> None:
    response, _ = run("Build a website with online ordering.")
    missing = [item for item in response.requirements if item.status == RequirementStatus.MISSING]
    assert all(item.evidence == [] for item in missing)
    assert any("page list" in item.statement for item in missing)
    assert any("ordering and payment" in item.statement for item in missing)
    assert any("intended users" in item.statement for item in missing)
    assert any("How should online ordering and payment work?" == item.question for item in response.questions)


def test_missing_budget_and_acceptance_criteria_detected_for_software_requests() -> None:
    response, _ = run("Build a website with online ordering.")
    missing = [item for item in response.requirements if item.status == RequirementStatus.MISSING]
    assert any("budget has not been specified" in item.statement for item in missing)
    assert any("Acceptance criteria" in item.statement for item in missing)
    assert any(item.question == "What is the budget for this work?" for item in response.questions)
    assert any(item.question == "What acceptance criteria will mark this work as complete?" for item in response.questions)


def test_budget_present_in_text_skips_missing_budget_decision() -> None:
    response, _ = run("Build a website. Budget is $5,000.")
    missing = [item for item in response.requirements if item.status == RequirementStatus.MISSING]
    assert not any("budget has not been specified" in item.statement for item in missing)


def test_acceptance_criteria_mention_skips_missing_decision() -> None:
    response, _ = run("Build a website. Launch criteria: all pages respond under 2 seconds.")
    missing = [item for item in response.requirements if item.status == RequirementStatus.MISSING]
    assert not any("Acceptance criteria" in item.statement for item in missing)


def test_questions_carry_reason_blocking_and_suggested_format() -> None:
    response, _ = run("Build a website with online ordering.")
    budget = next(item for item in response.questions if "budget" in item.question.casefold())
    assert budget.blocking is True
    assert budget.ambiguity == "missing"
    assert budget.reason and budget.suggested_format
    acceptance = next(item for item in response.questions if "acceptance" in item.question.casefold())
    assert acceptance.blocking is False
    assert acceptance.ambiguity == "missing"
    assert acceptance.suggested_format


def test_questions_are_not_generated_for_confirmed_requirements() -> None:
    response, _ = run("Build 5 pages within 2 weeks for $5,000 by March 15, 2027.")
    confirmed_ids = {item.id for item in response.requirements if item.status == RequirementStatus.CONFIRMED}
    for question in response.questions:
        assert not confirmed_ids.intersection(question.requirement_ids) or any(
            item.id in question.requirement_ids and item.status != RequirementStatus.CONFIRMED
            for item in response.requirements
        )


def test_duplicate_questions_are_merged_with_combined_requirement_ids() -> None:
    from app.analysis.questions import generate_questions
    from app.schemas import ExtractedRequirement, SourceEvidence

    requirements = [
        ExtractedRequirement(
            id="r1", category=RequirementCategory.OTHER, statement="The meaning of modern needs clarification.",
            status=RequirementStatus.UNCLEAR, confidence=0.5,
            evidence=[SourceEvidence(source_id="client_request", quote="modern", start=0, end=6)],
        ),
        ExtractedRequirement(
            id="r2", category=RequirementCategory.OTHER, statement="The meaning of modern needs clarification.",
            status=RequirementStatus.UNCLEAR, confidence=0.5,
            evidence=[SourceEvidence(source_id="client_request", quote="modern", start=0, end=6)],
        ),
    ]
    questions = generate_questions(requirements)
    assert len(questions) == 1
    assert set(questions[0].requirement_ids) == {"r1", "r2"}


def test_conflict_question_is_marked_conflict_and_blocking() -> None:
    provider = MockGeminiProvider(
        GeminiExtraction(findings=[
            finding("online payments", "required", "Include online payments"),
            finding("online payments", "excluded", "Do not include online payments"),
        ]),
        ReconciliationBatch(conflicts=[Reconciliation(topic="online payments", explanation="Opposed statements.", question="Should we include online payments?")]),
    )
    response, _ = run("Include online payments. Do not include online payments.", provider)
    conflict = next(item for item in response.questions if item.ambiguity == "conflict")
    assert conflict.blocking is True
    assert conflict.question == "Should we include online payments?"


def test_build_clarification_message_returns_copy_ready_text() -> None:
    from app.analysis.questions import build_clarification_message
    from app.schemas import ClarificationQuestion

    question = ClarificationQuestion(
        id="q1", question="What is the budget for this work?", priority=1, requirement_ids=["r1"],
        reason="No budget was stated.", ambiguity="missing", blocking=True,
        suggested_format="A single figure in USD.",
    )
    message = build_clarification_message([question])
    assert "What is the budget for this work?" in message
    assert "blocks implementation" in message
    assert "Suggested format" in message
    assert "A single figure in USD." in message


def test_clarification_message_endpoint_echoes_questions() -> None:
    client = TestClient(app)
    payload = {"questions": [{
        "id": "q1", "question": "What is the budget for this work?", "priority": 1,
        "requirement_ids": ["r1"], "reason": "No budget stated.", "ambiguity": "missing",
        "blocking": True, "suggested_format": "A single figure in USD.",
    }]}
    response = client.post("/api/v1/clarifications/message", json=payload)
    assert response.status_code == 200
    assert "budget for this work" in response.json()["message"]


def test_empty_clarification_list_returns_friendly_message() -> None:
    from app.analysis.questions import build_clarification_message

    assert "No clarification questions" in build_clarification_message([])


def test_full_pipeline_wires_tasks_and_stack_candidates_for_software_project() -> None:
    response, _ = run("Build a website with online ordering by March 15, 2027. Budget is $5,000.")
    assert response.questions
    assert response.tasks, "action brief tasks should be wired into the analysis response"
    assert response.stack_candidates, "software project should have stack candidates"
    # Priorities reflect TOPSIS ranking category (1=high, 2=medium, 3=low).
    assert all(1 <= question.priority <= 3 for question in response.questions)
    assert all(task.category for task in response.tasks)


def test_full_pipeline_leaves_stack_candidates_empty_for_non_software() -> None:
    response = asyncio.run(analyze(
        ClientInput(text="Design our office garden layout.", project_type="other"),
        MockGeminiProvider(),
    ))
    assert response.stack_candidates == []


def test_gemini_output_requires_valid_pydantic_structure() -> None:
    try:
        GeminiExtraction.model_validate({"findings": [{"topic": "budget", "value": "100", "category": "constraint", "statement": "budget", "evidence_quote": "$100", "confidence": 2}]})
    except ValidationError:
        pass
    else:
        raise AssertionError("Invalid confidence should be rejected")
