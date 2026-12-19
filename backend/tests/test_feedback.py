"""End-to-end feedback-loop behavior with explicit LLM drafts and real checks."""

import asyncio
from types import SimpleNamespace

import pytest

from app.analysis.gemini_manager import GeminiKeyManager
from app.analysis.gemini_provider import LiveGeminiProvider, MockGeminiProvider
from app.analysis.models import BriefRequirement, GeminiBrief
from app.analysis.pipeline import analyze
from app.config import Settings
from app.schemas import ClientInput, VerificationIssue, VerificationReport


SOURCE = "Budget is $5,000. Build 4 pages."


def draft(budget="7,000", pages=4):
    return GeminiBrief(
        brief_markdown=f"# Project brief\n\nBudget is ${budget}.\nBuild {pages} pages.\n",
        requirements=[
            BriefRequirement(id="budget", category="constraint", statement=f"Budget is ${budget}.",
                             status="confirmed", evidence_quotes=["Budget is $5,000."]),
            BriefRequirement(id="pages", category="deliverable", statement=f"Build {pages} pages.",
                             status="confirmed", evidence_quotes=["Build 4 pages."]),
        ], questions=[],
    )


def run(provider, **options):
    settings = Settings(analysis_max_revisions=options.pop("max_revisions", 2), **options)
    return asyncio.run(analyze(ClientInput(text=SOURCE, project_type="software"), provider, settings=settings))


def test_corrected_llm_draft_is_the_final_editable_brief():
    corrected = draft("5,000")
    provider = MockGeminiProvider(draft(), revisions=[corrected])
    response = run(provider)
    assert provider.extract_calls == 1 and provider.revise_calls == 1
    assert response.brief_markdown == corrected.brief_markdown
    assert response.requirements[0].statement == corrected.requirements[0].statement
    assert response.extractor_results[0].requirements == response.requirements
    assert not response.verification.issues
    assert response.verification.initial_issue_count == 1  # duplicate locations counted once
    assert response.verification.revision_stop_reason == "resolved"
    assert response.verification.revision_history[0].accepted
    assert not any("potential grounding" in warning for warning in response.warnings)


def test_two_progressively_improved_revisions_are_checked():
    provider = MockGeminiProvider(draft(pages=8), revisions=[draft("5,000", 8), draft("5,000", 4)])
    response = run(provider)
    assert provider.revise_calls == 2
    assert response.verification.initial_issue_count == 2
    assert [attempt.issues_after for attempt in response.verification.revision_history] == [1, 0]
    assert response.brief_markdown == draft("5,000", 4).brief_markdown


def test_revision_limit_keeps_partial_improvement_and_remaining_flags():
    provider = MockGeminiProvider(draft(pages=8), revisions=[draft("5,000", 8), draft("5,000", 4)])
    response = run(provider, max_revisions=1)
    assert provider.revise_calls == 1
    assert response.brief_markdown == draft("5,000", 8).brief_markdown
    assert response.verification.issues
    assert response.verification.revision_stop_reason == "max_revisions"
    assert response.analysis_status == "mock"


@pytest.mark.parametrize("candidate,reason", [(draft(), "repeated_response"), (draft("9,000"), "no_improvement"), (draft("9,000", 8), "no_improvement")])
def test_repeated_equal_or_worse_draft_does_not_replace_the_original(candidate, reason):
    original = draft()
    provider = MockGeminiProvider(original, revisions=[candidate])
    response = run(provider)
    assert provider.revise_calls == 1
    assert response.brief_markdown == original.brief_markdown
    assert response.verification.revision_stop_reason == reason
    assert not response.verification.revision_history[0].accepted


def test_invalid_revision_keeps_the_previous_valid_draft():
    candidate = draft("5,000")
    candidate.requirements[0].evidence_quotes = ["Invented quotation"]
    response = run(MockGeminiProvider(draft(), revisions=[candidate]))
    assert response.brief_markdown == draft().brief_markdown
    assert response.verification.revision_stop_reason == "invalid_response"


@pytest.mark.parametrize("error,reason", [(RuntimeError("outage"), "provider_error"), (TimeoutError(), "timeout")])
def test_revision_failure_preserves_the_best_checked_draft(error, reason):
    class FailedRevision(MockGeminiProvider):
        async def revise(self, *args):
            raise error

    response = run(FailedRevision(draft()))
    assert response.brief_markdown == draft().brief_markdown
    assert response.verification.revision_stop_reason == reason
    assert response.verification.issues


def test_total_revision_time_is_bounded():
    class SlowRevision(MockGeminiProvider):
        async def revise(self, *args):
            await asyncio.sleep(1)
            return draft("5,000")

    response = run(SlowRevision(draft()), analysis_revision_timeout_seconds=0.01)
    assert response.brief_markdown == draft().brief_markdown
    assert response.verification.revision_stop_reason == "timeout"


def test_failed_verification_does_not_masquerade_as_improvement(monkeypatch):
    def fail(*args):
        raise RuntimeError("checker unavailable")

    monkeypatch.setattr("app.analysis.feedback.verify_brief", fail)
    response = run(MockGeminiProvider(draft(), revisions=[draft("5,000")]))
    assert response.brief_markdown == draft().brief_markdown
    assert response.verification.revision_stop_reason == "verification_unavailable"


def test_losing_checker_coverage_does_not_look_like_a_clean_revision(monkeypatch):
    monkeypatch.setattr("app.analysis.feedback.verify_brief", lambda *args: (
        VerificationReport(status="limited", limitations=["Checker stopped working"]), [],
    ))
    response = run(MockGeminiProvider(draft(), revisions=[draft("5,000")]))
    assert response.brief_markdown == draft().brief_markdown
    assert response.verification.revision_stop_reason == "verification_unavailable"
    assert response.verification.issues


def test_no_revision_for_clean_output_or_disabled_loop():
    clean = MockGeminiProvider(draft("5,000"))
    assert run(clean).verification.revision_stop_reason == "not_needed"
    assert clean.revise_calls == 0
    disabled = MockGeminiProvider(draft())
    assert run(disabled, max_revisions=0).verification.revision_stop_reason == "disabled"
    assert disabled.revise_calls == 0


def test_duplicate_weak_flags_do_not_trigger_the_loop(monkeypatch):
    report = VerificationReport(status="needs_review", issues=[
        VerificationIssue(checker="spacy", kind="unsupported_entity", message="Check entity", generated_quote="Stripe", requirement_id=location)
        for location in (None, "payment")
    ])
    monkeypatch.setattr("app.analysis.pipeline.verify_brief", lambda *args: (report, []))
    provider = MockGeminiProvider(draft("5,000"))
    response = run(provider)
    assert provider.revise_calls == 0
    assert response.verification.initial_issue_count == 0.4
    assert response.verification.revision_stop_reason == "below_threshold"


def test_two_distinct_weak_flags_stay_below_weighted_threshold(monkeypatch):
    report = VerificationReport(status="needs_review", issues=[
        VerificationIssue(checker="spacy", kind="unsupported_entity", message="Check entity", generated_quote=name)
        for name in ("Stripe", "PayPal")
    ])
    monkeypatch.setattr("app.analysis.pipeline.verify_brief", lambda *args: (report, []))
    provider = MockGeminiProvider(draft("5,000"), revisions=[draft("5,000")])
    response = run(provider)
    assert provider.revise_calls == 0
    assert response.verification.initial_issue_count == 0.8


def test_single_reversed_instruction_triggers_revision():
    text = "Do not include online payments."
    initial = GeminiBrief(brief_markdown="# Scope\nInclude online payments.", requirements=[], questions=[])
    corrected = GeminiBrief(brief_markdown="# Scope\nDo not include online payments.", requirements=[], questions=[])
    provider = MockGeminiProvider(initial, revisions=[corrected])
    response = asyncio.run(analyze(ClientInput(text=text), provider))
    assert provider.revise_calls == 1
    assert response.brief_markdown == corrected.brief_markdown
    assert not response.verification.issues


def test_revision_prompt_contains_original_request_draft_feedback_and_context():
    calls = []

    async def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text=draft("5,000").model_dump_json())

    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    provider = LiveGeminiProvider(GeminiKeyManager([("test", "fake")], client_factory=lambda key: client))
    feedback = VerificationReport(status="needs_review", issues=[
        VerificationIssue(checker="regex", kind="unsupported_value", message="Budget differs from source", generated_quote="$7,000")
    ])
    result = asyncio.run(provider.revise(SOURCE, draft(), feedback, "Existing store branding"))
    assert result == draft("5,000")
    contents = calls[0]["contents"]
    assert SOURCE in contents and "$7,000" in contents and "Budget differs from source" in contents
    assert "Existing store branding" in contents
    assert "Retain all explicitly requested capabilities" in contents
    config = calls[0]["config"]
    assert config.response_schema is None
    assert config.response_mime_type == "application/json"
    assert 'GeminiBrief' in config.system_instruction
