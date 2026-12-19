import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from app.analysis.hybrid_verification import verify_ledger
from app.analysis.ledger import AtomicExtraction, AtomicRequirement, build_ledger
from app.analysis.segments import segment_source
from app.analysis.semantic_models import OnnxEmbedding, OnnxNLI, SemanticUnavailable
from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.pipeline import analyze
from app.config import Settings
from app.schemas import ClientInput, VerificationReport


def record(id, statement, evidence="S001", *, status="confirmed", modality="required", polarity="positive", category="feature"):
    return AtomicRequirement(id=id, statement=statement, category=category, status=status,
                             modality=modality, polarity=polarity, evidence_ids=[evidence] if evidence else [])


class FakeEmbeddings:
    model_id = "fake-embeddings-v1"

    async def embed(self, texts, deadline):
        return np.asarray([[1.0 if "order" in text.lower() else 0.0,
                            1.0 if "price" in text.lower() else 0.0, 1.0] for text in texts], dtype=np.float32)


class FakeNLI:
    model_id = "fake-nli-v1"

    def __init__(self, mapping=None, fail=False):
        self.mapping = mapping or {}
        self.fail = fail
        self.calls = []

    async def predict(self, pairs, deadline):
        self.calls.append(pairs)
        if self.fail:
            raise TimeoutError("inference deadline")
        result = []
        for premise, hypothesis in pairs:
            label = self.mapping.get((premise, hypothesis), "neutral")
            result.append({name: 0.9 if name == label else 0.05 for name in
                           ("entailment", "contradiction", "neutral")})
        return result


def run(source, records, mapping=None, *, nli=None, embedder=None, settings=None):
    ledger, warnings = build_ledger(AtomicExtraction(requirements=records), segment_source(source, "client"))
    assert not warnings
    report = asyncio.run(verify_ledger(ledger, VerificationReport(status="passed"),
                                       settings or Settings(semantic_mode="auto"),
                                       FakeEmbeddings() if embedder is None else embedder,
                                       nli or FakeNLI(mapping)))
    return ledger, report


def test_paraphrase_and_vague_request_are_supported_without_reclassification():
    source = "Customers should browse products. The website should be fast."
    records = [record("R1", "Customers can explore a product catalogue."),
               record("R2", "The website should provide fast performance.", "S002", status="unclear")]
    mapping = {(source.split(". ")[0] + ".", records[0].statement): "entailment",
               ("The website should be fast.", records[1].statement): "entailment"}
    ledger, report = run(source, records, mapping)
    assert [item.state for item in report.requirement_results] == ["supported", "supported"]
    assert ledger.get("R2").status == "unclear"
    assert ledger.get("R2").verification.state == "supported"


def test_contradiction_beats_similarity_and_unsupported_detail_is_neutral():
    source = "Customers should browse products. We have not selected a payment provider."
    records = [record("R1", "Customers must not browse products."),
               record("R2", "Stripe integration is mandatory.", "S002")]
    mapping = {("Customers should browse products.", records[0].statement): "contradiction"}
    _, report = run(source, records, mapping)
    assert report.requirement_results[0].state == "contradicted"
    assert report.requirement_results[1].state == "unsupported"


def test_exact_constraints_and_modality_override_nli_entailment():
    source = "Our budget is ₹50,000 and deadline is 30 days. We would prefer launch by June 1, 2027."
    records = [record("R1", "Budget is ₹30,000.", category="constraint"),
               record("R2", "Launch by June 1, 2027 is mandatory.", "S002", category="deadline")]
    nli = FakeNLI({(source.split(". ")[0] + ".", records[0].statement): "entailment",
                   ("We would prefer launch by June 1, 2027.", records[1].statement): "entailment"})
    _, report = run(source, records, nli=nli)
    assert [item.state for item in report.requirement_results] == ["contradicted", "contradicted"]
    assert any("preference" in message.lower() for message in report.requirement_results[1].deterministic_findings)
    _, direction = run("Budget must not exceed $5,000.",
                       [record("R1", "Budget must be at least $5,000.", category="constraint")])
    assert direction.requirement_results[0].state == "contradicted"
    _, attached = run("Website budget is $5,000 and mobile budget is $10,000.",
                      [record("R1", "Mobile budget is $5,000.", category="constraint")])
    assert attached.requirement_results[0].state == "unsupported"
    _, equivalent = run("Deliver within 2 weeks.",
                        [record("R1", "Deliver within 14 days.", category="deadline")],
                        {("Deliver within 2 weeks.", "Deliver within 14 days."): "entailment"})
    assert equivalent.requirement_results[0].state == "supported"


def test_markers_apply_to_their_own_action_only():
    cases = [
        ("Customers can browse products but must not register.",
         "Customers can browse products.", "entailment"),
        ("Ordering is required while modern design is preferred.",
         "Ordering is required.", "entailment"),
        ("Customers must order products, and if demand grows add analytics.",
         "Customers must order products.", "entailment"),
    ]
    for source, statement, label in cases:
        _, report = run(source, [record("R1", statement)], {(source, statement): label})
        assert report.requirement_results[0].state == "supported"
        assert not report.requirement_results[0].deterministic_findings


def test_explicit_exclusion_overrides_entailment():
    source = "Customers must not register."
    statement = "Customers can register."
    _, report = run(source, [record("R1", statement)], {(source, statement): "entailment"})
    assert report.requirement_results[0].state == "contradicted"


def test_retrieved_support_does_not_validate_irrelevant_displayed_evidence():
    source = "The website uses blue branding. Customers can browse products."
    statement = "Customers can browse products."
    _, report = run(source, [record("R1", statement)],
                    {("Customers can browse products.", statement): "entailment"})
    result = report.requirement_results[0]
    assert result.state == "uncertain"
    assert result.cited_evidence_ids == ["S001"]
    assert "S002" in result.retrieved_evidence_ids


def test_reverse_coverage_finds_one_missing_action_without_promoting_it():
    source = "Hello team. Customers can browse products, view prices and place orders."
    records = [record("R1", "Customers can browse products.", "S002"),
               record("R2", "Customers can view prices.", "S002")]
    nli = FakeNLI({("Customers can browse products", records[0].statement): "entailment",
                   (records[1].statement, "view prices"): "entailment"})
    ledger, report = run(source, records, nli=nli)
    assert len([finding for finding in report.coverage_findings if finding.state == "potential_omission"]) == 1
    assert report.coverage_findings[-1].source_quote == "place orders"
    assert len(ledger.requirements) == 2


def test_conflicting_source_and_model_failure():
    source = "Allow customer accounts. Do not allow customer accounts."
    claim = record("R1", "Customer accounts are allowed.")
    mapping = {("Allow customer accounts.", claim.statement): "entailment",
               ("Do not allow customer accounts.", claim.statement): "contradiction"}
    _, report = run(source, [claim], mapping)
    assert report.requirement_results[0].state == "uncertain"
    _, degraded = run(source, [claim], nli=FakeNLI(fail=True))
    assert degraded.semantic_available is False
    assert degraded.requirement_results[0].state == "uncertain"
    assert degraded.status == "limited"


def test_invalid_nli_scores_degrade_without_false_support():
    class BadNLI(FakeNLI):
        async def predict(self, pairs, deadline):
            return [{"LABEL_0": 1.0} for _ in pairs]

    _, report = run("Build a website.", [record("R1", "Build a website.")], nli=BadNLI())
    assert report.semantic_available is False
    assert report.requirement_results[0].state == "supported"
    assert report.requirement_results[0].method == "direct_match"


def test_exclusion_conditional_and_no_code_hyphen():
    source = "No customer accounts. If demand grows, add analytics. Use a no-code platform."
    records = [record("R1", "Customer registration is excluded.", modality="prohibited", polarity="negative"),
               record("R2", "Add analytics if demand grows.", "S002", modality="conditional"),
               record("R3", "Use a no-code platform.", "S003")]
    mapping = {("No customer accounts.", records[0].statement): "entailment",
               ("If demand grows, add analytics.", records[1].statement): "entailment",
               ("Use a no-code platform.", records[2].statement): "entailment"}
    _, report = run(source, records, mapping)
    assert [item.state for item in report.requirement_results] == ["supported"] * 3
    _, promoted = run(source, [record("R1", "Add analytics now.", "S002")], mapping)
    assert promoted.requirement_results[0].state == "contradicted"


def test_reverse_coverage_detects_missing_deadline_and_ignores_background():
    source = "Hello team. Budget is $5,000 and deadline is 30 days."
    claim = record("R1", "Budget is $5,000.", "S002", category="constraint")
    _, report = run(source, [claim], {("Budget is $5,000", claim.statement): "entailment"})
    assert [item.source_quote for item in report.coverage_findings if item.state == "potential_omission"] == ["deadline is 30 days"]
    assert all("Hello" not in item.source_quote for item in report.coverage_findings)


def test_cross_sentence_support_and_explicit_citation_survives_low_similarity():
    source = "This is a clothing store. Customers should browse products. A. B. C. D."
    claim = record("R1", "Clothing store customers can browse products.", "S002")
    claim.evidence_ids = ["S001", "S002"]
    nli = FakeNLI({("This is a clothing store. Customers should browse products.", claim.statement): "entailment"})
    ledger, report = run(source, [claim], nli=nli)
    assert report.requirement_results[0].state == "supported"
    assert report.requirement_results[0].cited_evidence_ids == ["S001", "S002"]
    assert (ledger.segments[1].text, claim.statement) in nli.calls[0]


def test_onnx_nli_reads_actual_label_mapping():

    class Tokenizer:
        def encode(self, *args):
            return SimpleNamespace(ids=[1, 2], attention_mask=[1, 1], type_ids=[0, 0])
        def token_to_id(self, name):
            return 0

    class Session:
        def get_inputs(self):
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]
        def run(self, *_):
            return [np.asarray([[0.0, 0.0, 5.0]])]

    with patch.object(Path, "read_text", return_value=json.dumps({"id2label": {"0": "neutral", "1": "contradiction", "2": "entailment"}})):
        model = OnnxNLI(Path(__file__).parent, "mock")
        model._load = lambda: (Session(), Tokenizer())
        result = asyncio.run(model.predict([("premise", "hypothesis")], 2))
        assert result[0]["entailment"] > 0.9


def test_missing_local_model_fails_explicitly():
    model = OnnxEmbedding(Path(__file__).parent / "nonexistent-semantic-model", "missing")
    with pytest.raises(SemanticUnavailable, match="missing"):
        asyncio.run(model.embed(["source"], 2))


def test_embedding_cache_reuses_source_vectors():
    class Tokenizer:
        def encode(self, *args):
            return SimpleNamespace(ids=[1, 2], attention_mask=[1, 1], type_ids=[0, 0])
        def token_to_id(self, name):
            return 0

    class Session:
        calls = 0
        def get_inputs(self):
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]
        def run(self, *_):
            self.calls += 1
            return [np.asarray([[[1.0, 0.0], [1.0, 0.0]]])]

    session = Session()
    model = OnnxEmbedding(Path(__file__).parent, "mock-cache")
    model._load = lambda: (session, Tokenizer())
    first = asyncio.run(model.embed(["Source sentence."], 2))
    second = asyncio.run(model.embed(["Source sentence."], 2))
    assert session.calls == 1
    np.testing.assert_array_equal(first, second)


def test_pipeline_integrates_semantic_results_without_extra_gemini_call(monkeypatch):
    source = "Customers should browse products."
    claim = record("R1", "Customers can explore a catalogue.")
    nli = FakeNLI({(source, claim.statement): "entailment"})
    monkeypatch.setattr("app.analysis.pipeline.get_semantic_models", lambda settings: (FakeEmbeddings(), nli))
    provider = MockGeminiProvider(AtomicExtraction(title="Store", requirements=[claim]))
    response = asyncio.run(analyze(ClientInput(text=source), provider, settings=Settings(semantic_mode="auto")))
    assert provider.extract_calls == 1 and provider.revise_calls == 0
    assert response.requirements[0].verification["state"] == "supported"
    assert response.verification.requirement_results[0].method == "nli"
    assert response.verification.semantic_available is True


def test_pipeline_degrades_gracefully_without_local_models(monkeypatch):
    class ScriptedProvider:
        calls = 0
        async def extract(self, *_):
            self.calls += 1
            return AtomicExtraction(title="Store", requirements=[record("R1", "Build a website.")])

    monkeypatch.setattr("app.analysis.pipeline.get_semantic_models", lambda settings: (None, None))
    provider = ScriptedProvider()
    response = asyncio.run(analyze(ClientInput(text="Build a website."), provider,
                                   settings=Settings(semantic_mode="auto")))
    assert provider.calls == 1
    assert response.analysis_status == "degraded"
    assert response.verification.semantic_available is False
    assert response.requirements[0].verification["state"] == "supported"
    assert response.requirements[0].verification["method"] == "direct_match"
    assert any("semantic" in warning.lower() for warning in response.warnings)


def test_direct_match_is_narrow_and_negative_claims_are_checked():
    from app.analysis.ledger import VerificationState

    records = [record("R1", "Staff can export reports."),
               record("R2", "Staff must not register.", "S002", modality="prohibited", polarity="negative")]
    source = "Staff can export reports. Staff must not register."
    ledger, report = run(source, records, embedder=None, nli=FakeNLI(fail=True))
    assert [item.verification.state for item in ledger.requirements] == [VerificationState.SUPPORTED] * 2
    assert report.semantic_available is False and report.status == "limited"
    assert all(result.method == "direct_match" for result in report.requirement_results)
    _, paraphrase = run("Staff can export reports.", [record("R1", "Staff can download reports.")],
                        nli=FakeNLI(fail=True))
    assert paraphrase.requirement_results[0].state == "uncertain"


def test_reverse_coverage_retains_pdf_qualification_even_with_forward_entailment():
    source = "Staff can export PDF reports."
    statement = "Staff can export reports."
    _, report = run(source, [record("R1", statement)],
                    {(source, statement): "entailment", (statement, source): "entailment"})
    assert report.coverage_findings[0].state == "potential_omission"


def test_unsupported_claim_is_kept_in_details_and_omitted_from_brief(monkeypatch):
    source = "We have not selected a payment provider."
    claim = record("R1", "Stripe integration is mandatory.")
    monkeypatch.setattr("app.analysis.pipeline.get_semantic_models", lambda settings: (FakeEmbeddings(), FakeNLI()))
    provider = MockGeminiProvider(AtomicExtraction(title="Store", requirements=[claim]))
    response = asyncio.run(analyze(ClientInput(text=source), provider, settings=Settings(semantic_mode="auto")))
    assert response.requirements[0].status == "confirmed"
    assert response.requirements[0].verification["state"] == "unsupported"
    assert "## Functional requirements" not in response.brief_markdown
    assert "Stripe integration is mandatory." not in response.brief_markdown
    assert "Claims requiring review" not in response.brief_markdown
