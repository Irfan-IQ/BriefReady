"""Unit coverage for standalone extraction utilities, outside the live brief pipeline."""

import asyncio
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.analysis.comparison import compare_findings
from app.analysis.evidence import validate_evidence
from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.models import Finding, GeminiExtraction, NormalizedInput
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


def test_plain_text_normalization_preserves_offsets() -> None:
    text = "Build a site.\r\nKeep this exact phrase: **fast**."
    normalized = normalize_plain_text(ClientInput(text=text))
    assert normalized.markdown == text
    quote = "**fast**"
    evidence = validate_evidence(finding("speed", "required", quote), normalized)
    assert evidence is not None
    assert text[evidence.start:evidence.end] == quote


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
