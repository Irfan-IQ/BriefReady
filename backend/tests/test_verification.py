"""Grounding checks remain independent from the LLM's final response."""

import asyncio

import pytest

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.models import BriefRequirement, GeminiBrief, NormalizedInput, SpacyOutput
from app.analysis.pipeline import analyze
from app.analysis.regex_extractor import extract_regex
from app.analysis.spacy_extractor import extract_spacy
from app.analysis.verification import verify_brief
from app.schemas import ClientInput


def report_for(text, markdown, requirements=None, spacy_result=None):
    return verify_brief(NormalizedInput(text, text, "client_request"), markdown, requirements or [],
                        spacy_result if spacy_result is not None else extract_spacy(text), extract_regex(text))[0]


@pytest.mark.parametrize("claim", ["Budget is $7,000.", "Deliver by March 15, 2028.", "Build 8 pages.", "Complete within 5 weeks."])
def test_flags_changed_explicit_values_in_final_markdown(claim):
    report = report_for("Budget is $5,000. Deliver by March 15, 2027. Build 4 pages within 2 weeks.", f"# Project brief\n\n{claim}")
    assert report.status == "needs_review"
    assert any(item.checker == "regex" and item.kind == "unsupported_value" for item in report.issues)


def test_normalizes_equivalent_dates_money_and_plural_units():
    report = report_for("Budget is $5,000. Deliver by March 15, 2027. Build 4 pages within 2 weeks.",
                        "# Brief\nBudget is USD 5000. Deliver by 2027-03-15. Build 4 pages within 2 weeks.")
    assert not report.issues


def test_checks_assertions_in_headings():
    assert report_for("Build a website.", "## Budget: $90,000").issues


def test_questions_and_recommendations_are_not_confirmed_claims():
    report = report_for("Build a website.", """# Website
## Open decisions
### Budget
Would $5,000 work?
## Recommendations
- Consider delivery by March 15, 2027.
## Confirmed scope
- Build a website.
""")
    assert not report.issues


def test_leaving_unresolved_section_resumes_fact_checking():
    report = report_for("Build a website.", "## Open decisions\nWhat is the budget?\n## Confirmed scope\nBudget is $5,000.")
    assert report.issues


def test_detects_reversed_instruction_from_spacy_action_semantics():
    report = report_for("Do not include online payments.", "# Scope\nInclude online payments.")
    issue = next(item for item in report.issues if item.kind == "contradiction")
    assert issue.checker == "spacy"
    assert "not" in issue.source_quote.lower()


def test_detects_invented_entity_when_ner_is_available(monkeypatch):
    monkeypatch.setattr("app.analysis.verification.extract_spacy", lambda text: SpacyOutput(entities=[("Stripe", "ORG")]))
    report = report_for("Customers can place orders online.", "Orders use Stripe.", spacy_result=SpacyOutput())
    assert any(item.kind == "unsupported_entity" and item.generated_quote == "Stripe" for item in report.issues)


def test_context_entities_are_not_treated_as_new_hallucinations(monkeypatch):
    monkeypatch.setattr("app.analysis.verification.extract_spacy", lambda text: SpacyOutput(entities=[("Stripe", "ORG")]))
    report, _ = verify_brief(NormalizedInput("Build a website.", "Build a website.", "client_request"),
                             "Use Stripe.", [], SpacyOutput(), [], "The existing store uses Stripe.")
    assert not report.issues


def test_spacy_silence_and_normal_paraphrases_are_not_hallucinations():
    report = report_for("I'd like to update stock and place orders online.",
                        "Manage inventory and enable online ordering.", spacy_result=SpacyOutput())
    assert not report.issues


def test_novel_capability_is_flagged_as_unverified_not_proven_false():
    report = report_for("Build a website.", "Include online payments.")
    assert any(item.kind == "unverified_capability" for item in report.issues)


def test_fallback_reports_limited_semantic_coverage():
    report = report_for("Build a website.", "Build a website.",
                        spacy_result=SpacyOutput(warnings=["Language model unavailable: reduced extraction mode"]))
    assert report.status == "limited"
    assert report.limitations and not report.issues


def test_failed_checker_does_not_prevent_other_checker_from_running():
    source = "Budget is $5,000."
    report, results = verify_brief(NormalizedInput(source, source, "client_request"), "Budget is $7,000.", [],
                                   RuntimeError(), extract_regex(source))
    assert report.issues and report.limitations
    assert [item.extractor for item in results] == ["spacy", "regex"]


def test_pipeline_flags_unsupported_requirement_and_preserves_llm_output():
    source = "Budget is $5,000."
    output = GeminiBrief(brief_markdown="# Budget\nBudget is $7,000.", requirements=[
        BriefRequirement(id="budget", category="constraint", statement="Budget is $7,000.",
                         status="confirmed", evidence_quotes=[source]),
    ], questions=[])
    response = asyncio.run(analyze(ClientInput(text=source), MockGeminiProvider(output)))
    assert response.brief_markdown == output.brief_markdown
    assert response.requirements[0].status == "confirmed"
    assert response.requirements[0].statement == output.requirements[0].statement
    assert any(item.requirement_id == "budget" for item in response.verification.issues)
    assert response.analysis_status == "degraded"


def test_checker_failure_preserves_a_valid_model_response(monkeypatch):
    def fail(text):
        raise RuntimeError("unavailable")

    monkeypatch.setattr("app.analysis.pipeline.extract_spacy", fail)
    output = GeminiBrief(brief_markdown="# Website\nBuild a website.", requirements=[], questions=[])
    response = asyncio.run(analyze(ClientInput(text="Build a website."), MockGeminiProvider(output)))
    assert response.brief_markdown == output.brief_markdown
    assert response.verification.status == "limited"
