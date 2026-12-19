"""The final displayed brief and classifications belong to the LLM."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.analysis.gemini_manager import GeminiKeyManager, GeminiServiceUnavailable
from app.analysis.gemini_provider import LiveGeminiProvider, MockGeminiProvider
from app.analysis.models import BriefRequirement, GeminiBrief, SpacyOutput
from app.analysis.ledger import AtomicExtraction, AtomicRequirement
from app.analysis.pipeline import analyze
from app.main import app
from app.schemas import ClarificationQuestion, ClientInput, RequirementStatus


TEXT = "I want customers to place orders online."


def model_output(**updates):
    data = dict(
        title="Online Store", brief_markdown="# Online Store\n\nEnable customer ordering.\n\n## Open decisions\nConfirm payment methods.\n",
        requirements=[BriefRequirement(
            id="orders", category="feature", statement="Enable customer ordering.",
            status="confirmed", evidence_quotes=[TEXT],
        ), BriefRequirement(id="payment", category="feature", statement="Payment methods are unspecified.", status="missing")],
        questions=[ClarificationQuestion(id="payment-question", question="Which payment methods should customers use?",
                                        priority=2, requirement_ids=["payment"], blocking=True)],
    )
    data.update(updates)
    return GeminiBrief(**data)


def run(output=None, provider=None, **kwargs):
    return asyncio.run(analyze(ClientInput(text=TEXT, project_type="software"),
                               provider or MockGeminiProvider(output or model_output()), **kwargs))


def test_llm_authors_final_brief_requirements_and_questions_verbatim():
    output = model_output()
    response = run(output)
    assert response.brief_markdown == output.brief_markdown
    assert response.chat_title == output.title
    assert response.questions == output.questions
    assert [item.statement for item in response.requirements] == [item.statement for item in output.requirements]
    assert [item.status for item in response.requirements] == [item.status for item in output.requirements]
    assert [item.extractor for item in response.extractor_results] == ["gemini", "spacy", "regex"]
    assert response.tasks and response.stack_candidates
    # No generic budget, deadline, page-count, or acceptance checklist is added.
    assert len(response.requirements) == 2


def test_normal_paraphrases_are_not_downgraded_by_word_overlap():
    response = run()
    assert response.requirements[0].status == "confirmed"
    assert response.requirements[0].statement == "Enable customer ordering."


def test_llm_unclear_status_is_preserved():
    output = model_output()
    output.requirements[0].status = RequirementStatus.UNCLEAR
    assert run(output).requirements[0].status == "unclear"


def test_independent_checks_do_not_merge_or_reclassify_output(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Legacy interpretation must not affect the final brief")

    monkeypatch.setattr("app.analysis.comparison.compare_findings", forbidden)
    monkeypatch.setattr("app.analysis.support.assess_support", forbidden)
    monkeypatch.setattr("app.analysis.questions.add_missing_decisions", forbidden)
    monkeypatch.setattr("app.analysis.questions.generate_questions", forbidden)
    assert run().brief_markdown == model_output().brief_markdown


@pytest.mark.parametrize("kind", ["empty", "invalid-evidence", "duplicate-id", "invalid-reference", "missing-evidence", "missing-with-evidence"])
def test_invalid_model_response_fails_without_a_template_fallback(kind):
    output = model_output()
    if kind == "empty":
        output.brief_markdown = "  \n"
    elif kind == "invalid-evidence":
        output.requirements[0].evidence_quotes = ["Invented quotation"]
    elif kind == "duplicate-id":
        output.requirements[1].id = output.requirements[0].id
    elif kind == "invalid-reference":
        output.questions[0].requirement_ids = ["nonexistent"]
    elif kind == "missing-evidence":
        output.requirements[0].evidence_quotes = []
    else:
        output.requirements[1].evidence_quotes = [TEXT]
    with pytest.raises(GeminiServiceUnavailable):
        run(output)


@pytest.mark.parametrize("failure", [GeminiServiceUnavailable("unavailable"), TimeoutError(), ValueError("invalid JSON")])
def test_model_failure_never_becomes_a_successful_rule_based_brief(failure):
    class FailedProvider:
        async def extract(self, *args):
            raise failure

    with pytest.raises(GeminiServiceUnavailable):
        run(provider=FailedProvider())


def test_optional_recommendation_failure_preserves_llm_brief(monkeypatch):
    def fail(*args):
        raise RuntimeError("unavailable")

    monkeypatch.setattr("app.analysis.pipeline.generate_action_brief", fail)
    monkeypatch.setattr("app.analysis.pipeline.rank_candidates", fail)
    response = run()
    assert response.brief_markdown == model_output().brief_markdown
    assert response.questions == model_output().questions
    assert response.analysis_status == "mock"
    assert any("generation failed" in warning for warning in response.warnings)


def test_mock_mode_is_explicit_and_does_not_simulate_real_analysis():
    response = run(provider=MockGeminiProvider())
    assert response.analysis_status == "mock"
    assert "no LLM" in response.warnings[0]
    assert response.requirements == []
    assert "No LLM was called" in response.brief_markdown


def test_mock_analysis_route_matches_contract():
    response = TestClient(app).post("/api/v1/analyze", json={"text": TEXT, "project_type": "software"})
    assert response.status_code == 200
    assert response.json()["input"]["text"] == TEXT
    assert "No LLM was called" in response.json()["brief_markdown"]


def test_live_provider_requests_atomic_requirements_in_one_model_call(monkeypatch):
    monkeypatch.setattr("app.analysis.pipeline.extract_spacy", lambda text: SpacyOutput())
    calls = []

    async def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text=AtomicExtraction(title="Online Store", requirements=[
            AtomicRequirement(id="orders", category="feature", statement="Customers can place orders online.",
                              status="confirmed", modality="required", polarity="positive", evidence_ids=["S001"]),
        ]).model_dump_json())

    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    manager = GeminiKeyManager([("test", "fake")], client_factory=lambda key: client)
    provider = LiveGeminiProvider(manager)
    response = run(provider=provider, project_context="Existing store branding")
    assert len(calls) == 1
    config = calls[0]["config"]
    assert config.response_schema is None
    assert config.response_mime_type == "application/json"
    assert 'AtomicExtraction' in config.system_instruction
    assert "Existing store branding" in calls[0]["contents"]
    assert "Customers can place orders online." in response.brief_markdown
    assert response.requirements[0].evidence[0].quote == TEXT
    assert response.verification.revision_attempts == 0
