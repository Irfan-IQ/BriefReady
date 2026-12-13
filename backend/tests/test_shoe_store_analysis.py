"""Regression coverage for the real client request that produced 'add new.'."""

import asyncio

import spacy

from app.analysis.comparison import compare_findings
from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.models import Finding, GeminiExtraction, NormalizedInput
from app.analysis.pipeline import analyze
from app.analysis.spacy_extractor import extract_spacy
from app.analysis.support import assess_support
from app.schemas import ClientInput, RequirementCategory, RequirementStatus


SHOE_STORE_REQUEST = """Hi,

I own a shoe store and I'm looking to get a website developed for my business. I want customers to be able to browse different collections, check prices, and place orders online.

I'd also like to have options to add new products and update the available stock whenever needed.

Please let me know if you can help me with this and what the process would look like.

Looking forward to hearing from you.

Regards,
A Shoe Store Owner"""


def extracted_capabilities() -> list[Finding]:
    customer_quote = "I want customers to be able to browse different collections, check prices, and place orders online."
    owner_quote = "I'd also like to have options to add new products and update the available stock whenever needed."
    return [
        Finding(topic=topic, value="required", category=category,
                statement=statement, evidence_quote=quote)
        for topic, category, statement, quote in [
            ("website development", RequirementCategory.DELIVERABLE,
             "Develop a website for the client's shoe store business.",
             "I own a shoe store and I'm looking to get a website developed for my business."),
            ("collection browsing", RequirementCategory.FEATURE,
             "Customers should be able to browse different collections.", customer_quote),
            ("price viewing", RequirementCategory.FEATURE,
             "Customers should be able to check prices.", customer_quote),
            ("online ordering", RequirementCategory.FEATURE,
             "Customers should be able to place orders online.", customer_quote),
            ("product management", RequirementCategory.FEATURE,
             "Enable options to add new products.", owner_quote),
            ("inventory management", RequirementCategory.FEATURE,
             "Enable options to update available stock whenever needed.", owner_quote),
        ]
    ]


def test_shoe_store_confirms_capabilities_and_only_asks_for_open_decisions(monkeypatch):
    import app.analysis.pipeline as pipeline

    # Exercise reduced mode explicitly, regardless of installed language models.
    nlp = spacy.blank("en")
    nlp.add_pipe("sentencizer")
    monkeypatch.setattr(pipeline, "extract_spacy", lambda text: extract_spacy(text, nlp))
    capabilities = extracted_capabilities()
    response = asyncio.run(analyze(
        ClientInput(text=SHOE_STORE_REQUEST, project_type="software"),
        MockGeminiProvider(GeminiExtraction(findings=capabilities)),
    ))
    confirmed = [item for item in response.requirements if item.status == RequirementStatus.CONFIRMED]
    assert {item.statement for item in confirmed} == {item.statement for item in capabilities}
    assert not any(item.status == RequirementStatus.UNCLEAR for item in response.requirements)
    assert "add new." not in response.brief_markdown
    assert "## Open decisions" in response.brief_markdown
    assert any("ordering and payment" in item.statement for item in response.requirements if item.status == RequirementStatus.MISSING)
    assert any("budget" in question.question for question in response.questions)
    assert not any("What exactly should be delivered" in question.question for question in response.questions)
    assert all(not {item.id for item in confirmed}.intersection(q.requirement_ids) for q in response.questions)
    for item in response.requirements:
        for evidence in item.evidence:
            assert SHOE_STORE_REQUEST[evidence.start:evidence.end] == evidence.quote


def test_grounded_paraphrases_do_not_require_literal_semantic_topic_labels():
    assert all(assess_support(item).clear for item in extracted_capabilities())


def test_source_grounding_still_rejects_invented_payment_details():
    claim = Finding(topic="online ordering", value="required", category=RequirementCategory.FEATURE,
                    statement="Customers should pay with credit cards through Stripe.",
                    evidence_quote="I want customers to be able to browse different collections, check prices, and place orders online.")
    assert not assess_support(claim).clear


def test_fallback_keeps_noun_and_does_not_guess_adjective_as_object():
    nlp = spacy.blank("en")
    nlp.add_pipe("sentencizer")
    result = extract_spacy("I'd like to add new products and update stock.", nlp)
    assert ("add", "new") not in result.verb_object_pairs
    assert ("add", "products") in result.verb_object_pairs
    assert not extract_spacy("Please add something wonderful.", nlp).findings


def test_merge_preserves_two_independent_capabilities_in_same_clause():
    quote = "Please add products and update stock."
    llm = Finding(topic="product management", value="required", category=RequirementCategory.FEATURE,
                  statement="Add products.", evidence_quote=quote)
    parser = Finding(topic="action:update:stock", value="required", category=RequirementCategory.FEATURE,
                     statement="Update stock.", evidence_quote="update stock")
    compared = compare_findings(NormalizedInput(quote, quote, "client_request"),
                                {"gemini": [llm], "spacy": [parser], "regex": []})
    assert len(compared.requirements) == 2
