import asyncio
from types import SimpleNamespace
from fastapi.testclient import TestClient

from app.dependencies import get_analysis_provider
from app.main import app
from app.analysis.gemini_provider import LiveGeminiProvider, MockGeminiProvider
from app.analysis.gemini_manager import GeminiKeyManager
from app.analysis.cache import cache_key, clear_cache, get_cached, set_cached
from app.analysis.ledger import AtomicExtraction, AtomicRequirement, Modality, build_ledger
from app.analysis.pipeline import analyze
from app.analysis.render import render_brief
from app.analysis.segments import resolve_evidence, segment_source, segment_sources
from app.schemas import ClientInput, ClarificationQuestion


TEXT = ("Hello team,\n- Customers should browse products, view prices and place orders.\n"
        "- We do not want customer accounts.\n- The site should be fast.\n"
        "- We haven't decided the payment provider.\n- Our budget is ₹50,000.\n"
        "- We would prefer launch by June 1, 2027.")


def claim(id, statement, category, status, modality, polarity, evidence_ids, **other):
    return AtomicRequirement(id=id, statement=statement, category=category, status=status,
                             modality=modality, polarity=polarity, evidence_ids=evidence_ids, **other)


def extraction():
    return AtomicExtraction(title="Clothing store website", objective="Build a clothing store website.", requirements=[
        claim("R1", "Customers can browse products.", "feature", "confirmed", "required", "positive", ["S002"]),
        claim("R2", "Customers can view prices.", "feature", "confirmed", "required", "positive", ["S002"]),
        claim("R3", "Customers can place orders.", "feature", "confirmed", "required", "positive", ["S002"]),
        claim("R4", "Customer accounts are excluded.", "feature", "confirmed", "prohibited", "negative", ["S003"]),
        claim("R5", "The site should be fast.", "other", "unclear", "required", "positive", ["S004"]),
        claim("R6", "Payment provider is undecided.", "other", "unclear", "undecided", "positive", ["S005"]),
        claim("R7", "Budget is ₹50,000.", "constraint", "confirmed", "required", "positive", ["S006"]),
        claim("R8", "Launch by June 1, 2027 is preferred.", "deadline", "confirmed", "preferred", "positive", ["S007"]),
        claim("R9", "Use Stripe.", "feature", "confirmed", "required", "positive", ["S999"]),
        claim("R10", "Clarify fulfillment process.", "other", "missing", "undecided", "positive", [], gap_origin="inferred"),
    ])


def test_segments_preserve_original_offsets_and_stability():
    first = segment_source(TEXT, "client")
    assert first == segment_source(TEXT, "client")
    assert [s.id for s in first] == [f"S{i:03d}" for i in range(1, 8)]
    assert all(TEXT[s.start:s.end] == s.text for s in first)
    assert first[1].text.startswith("- Customers")
    assert "not want" in first[2].text
    assert len(segment_source("Contact Dr. Smith. No accounts.", "email")) == 2


def test_ledger_quarantines_bad_evidence_and_renders_deterministically():
    ledger, warnings = build_ledger(extraction(), segment_source(TEXT, "client"))
    assert len(ledger.requirements) == 9
    assert len(warnings) == 1 and "R9" in warnings[0]
    public = ledger.public_requirements()
    assert [r.evidence[0].quote for r in public[:3]] == [ledger.segments[1].text] * 3
    assert all(TEXT[e.start:e.end] == e.quote for r in public for e in r.evidence)
    assert public[4].status == "unclear" and public[4].verification["state"] == "pending"
    assert ledger.filter(status="confirmed")
    assert ledger.get("R4").modality == Modality.PROHIBITED
    brief = render_brief(ledger)
    assert brief == render_brief(ledger)
    assert "## Explicit exclusions" in brief and "Customer accounts are excluded." in brief
    assert "## Preferences" in brief and "Launch by June 1, 2027 is preferred." in brief
    assert "Clarify fulfillment process." not in brief
    assert "Use Stripe" not in brief


def test_brief_is_clean_when_verification_is_incomplete_and_questions_exist():
    ledger, _ = build_ledger(extraction(), segment_source(TEXT, "client"))
    for item in ledger.requirements:
        item.verification.state = "uncertain"
    question = ClarificationQuestion(id="Q1", question="Which payment provider should be used?",
                                     priority=1, requirement_ids=["R6"])
    ledger.questions = [question]

    brief = render_brief(ledger)

    assert "## Project overview\n\nBuild a clothing store website." in brief
    assert "## Functional requirements\n\n- Customers can browse products." in brief
    assert "## Budget and timeline constraints" in brief
    assert "## Pending decisions" in brief and "Payment provider is undecided." in brief
    assert "verification" not in brief.lower()
    assert "confirm against the source" not in brief
    assert "Claims requiring review" not in brief
    assert "Clarification questions" not in brief and question.question not in brief
    assert ledger.questions == [question]
    assert all(item.verification.state == "uncertain" for item in ledger.requirements)


def test_atomic_pipeline_preserves_public_contract_without_revision():
    provider = MockGeminiProvider(extraction())
    response = asyncio.run(analyze(ClientInput(text=TEXT, project_type="software"), provider))
    assert provider.extract_calls == 1 and provider.revise_calls == 0
    assert len(response.requirements) == 9
    assert response.requirements[0].evidence_ids == ["S002"]
    assert response.requirements[0].evidence[0].quote == segment_source(TEXT, "client_request")[1].text
    assert any("R9" in warning for warning in response.warnings)
    assert response.brief_markdown.startswith("# Clothing store website")
    assert response.extractor_results[0].extractor == "gemini"
    assert response.model_dump()["requirements"][0]["evidence"][0]["start"] >= 0


def test_multiple_evidence_segments_and_controlled_update():
    segments = segment_source("Budget is ₹50,000. Launch by June 1, 2027 is preferred.", "memo")
    item = claim("R1", "Budget and preferred launch date.", "constraint", "confirmed", "preferred",
                 "positive", ["S001", "S002"])
    ledger, warnings = build_ledger(AtomicExtraction(requirements=[item]), segments)
    assert not warnings
    assert len(ledger.public_requirements()[0].evidence) == 2
    updated = ledger.update(item.model_copy(update={"statement": "Preferred budget and launch date."}))
    assert ledger.get("R1").statement != updated.get("R1").statement


def test_multiple_documents_require_unambiguous_evidence_ids():
    segments = segment_sources([("email", "Place orders.", {"type": "email"}),
                                ("pdf", "No accounts.", {"type": "pdf"})])
    assert resolve_evidence(["email:S001", "pdf:S001"], segments)[1].quote == "No accounts."
    try:
        resolve_evidence(["S001"], segments)
    except ValueError:
        pass
    else:
        raise AssertionError("Ambiguous segment ID accepted")


def test_invalid_duplicate_does_not_hide_valid_claim():
    segments = segment_source("Customers can browse products.", "client")
    invalid = claim("R1", "Use Stripe.", "feature", "confirmed", "required", "positive", ["S999"])
    valid = claim("R1", "Customers can browse products.", "feature", "confirmed", "required", "positive", ["S001"])
    ledger, warnings = build_ledger(AtomicExtraction(requirements=[invalid, valid]), segments)
    assert [item.statement for item in ledger.requirements] == [valid.statement]
    assert len(warnings) == 1


def test_cache_is_scoped_and_renews_analysis_identity():
    clear_cache()
    a = cache_key("same", "context", scope="user-a:project", configuration="software:model-a")
    b = cache_key("same", "context", scope="user-b:project", configuration="software:model-a")
    c = cache_key("same", "context", scope="user-a:project", configuration="hardware:model-a")
    assert len({a, b, c}) == 3
    response = asyncio.run(analyze(ClientInput(text=TEXT), MockGeminiProvider(extraction())))
    set_cached(a, response)
    first, second = get_cached(a), get_cached(a)
    assert first.analysis_id != second.analysis_id != response.analysis_id
    assert first.requirements == second.requirements
    assert get_cached(b) is None


def test_live_provider_requests_compact_atomic_schema_once():
    calls = []

    async def generate_content(**kwargs):
        calls.append(kwargs)
        data = extraction().model_dump()
        data["action_draft"] = [
            {"id": "browse", "requirement_ids": ["R1"], "depends_on": ["catalog"], "heading": "Product browsing",
             "instructions": "Organize the clothing catalog for browsing.",
             "completion_check": "A customer can browse the available clothes."},
            {"id": "catalog", "requirement_ids": ["R1"], "heading": "Catalog layout",
             "instructions": "Define the clothing catalog layout.", "completion_check": "The layout is reviewed."},
            {"id": "payment", "requirement_ids": ["R9"], "heading": "Stripe integration",
             "instructions": "Configure Stripe.", "completion_check": "Stripe is enabled."},
        ]
        return SimpleNamespace(text=AtomicExtraction.model_validate(data).model_dump_json())

    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    provider = LiveGeminiProvider(GeminiKeyManager([("test", "fake")], client_factory=lambda _: client))
    response = asyncio.run(analyze(ClientInput(text=TEXT), provider, cache_scope="test-user:test-project"))
    assert len(calls) == 1
    config = calls[0]["config"]
    assert config.response_schema is None
    assert config.response_mime_type == "application/json"
    assert 'AtomicExtraction' in config.system_instruction
    assert "[S002]" in calls[0]["contents"]
    assert "Write the actionable draft yourself" in config.system_instruction
    assert "A customer can browse the available clothes." in response.action_draft_markdown
    assert "Stripe" not in response.action_draft_markdown
    assert [task.id for task in response.tasks] == ["catalog", "browse"]
    assert response.tasks[1].depends_on == ["catalog"]
    assert response.requirements[0].evidence[0].quote in TEXT
    assert response.verification.revision_attempts == 0


def test_atomic_api_response_keeps_existing_cards_and_brief_fields():
    app.dependency_overrides[get_analysis_provider] = lambda: MockGeminiProvider(extraction())
    try:
        result = TestClient(app).post("/api/v1/analyze", json={"text": TEXT, "project_type": "software"})
    finally:
        app.dependency_overrides.pop(get_analysis_provider, None)
    assert result.status_code == 200
    body = result.json()
    assert body["requirements"][0]["evidence"][0]["quote"] in TEXT
    assert body["requirements"][0]["status"] == "confirmed"
    assert body["brief_markdown"].startswith("# Clothing store website")
    assert "tasks" in body and "stack_candidates" in body and "questions" in body
