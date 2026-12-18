import asyncio
import logging
from time import monotonic

import pytest
from httpx import ASGITransport, AsyncClient

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.gemini_manager import GeminiKeyManager, GeminiServiceUnavailable
from app.analysis.ledger import AtomicExtraction, AtomicRequirement, VerificationState, build_ledger
from app.analysis.models import NormalizedInput
from app.analysis.pipeline import analyze
from app.dependencies import get_analysis_provider
from app.main import app
from app.analysis.reconciliation import ReconciliationBatch, ReconciliationOperation, _candidate, reconcile, route
from app.analysis.segments import segment_source
from app.config import Settings
from app.schemas import ClientInput, CoverageFinding, RequirementVerificationResult, VerificationReport


SOURCE = "Customers can browse products. Staff can update inventory. Budget is $5,000."


def requirement(id, statement, evidence, *, category="feature"):
    return AtomicRequirement(id=id, statement=statement, category=category,
                             status="confirmed", modality="required", polarity="positive",
                             evidence_ids=[evidence])


def fixture():
    ledger, warnings = build_ledger(AtomicExtraction(requirements=[
        requirement("R001", "Customers can browse products.", "S001"),
        requirement("R002", "Budget is $7,000.", "S003", category="constraint"),
    ]), segment_source(SOURCE, "client"))
    assert not warnings
    ledger.get("R001").verification.state = VerificationState.SUPPORTED
    ledger.get("R002").verification.state = VerificationState.CONTRADICTED
    report = VerificationReport(status="needs_review", requirement_results=[
        RequirementVerificationResult(requirement_id="R001", state="supported", method="nli", explanation="supported"),
        RequirementVerificationResult(requirement_id="R002", state="contradicted", method="deterministic", explanation="wrong budget"),
    ], coverage_findings=[CoverageFinding(source_id="client", segment_id="S002",
                                          source_quote="Staff can update inventory", state="potential_omission",
                                          explanation="uncovered")])
    return ledger, report


def test_route_is_compact_and_accepted_target_is_locked():
    ledger, report = fixture()
    request = route(ledger, report)
    assert [item["id"] for item in request["disputed"]] == ["R002"]
    assert {item["id"] for item in request["evidence"]} == {"S002", "S003"}
    assert "brief_markdown" not in request
    with pytest.raises(ValueError, match="accepted"):
        _candidate(ledger, ReconciliationOperation(operation="update", requirement_id="R001",
                    statement="Customers may not browse.", evidence_ids=["S001"]), {"R002"}, {"S002"})
    assert ledger.get("R001").statement == "Customers can browse products."


def test_invalid_omission_and_duplicate_are_rejected():
    ledger, _ = fixture()
    with pytest.raises(ValueError, match="authorized omission"):
        _candidate(ledger, ReconciliationOperation(operation="add", omission_segment_id="S001",
                    statement="Staff can update inventory.", category="feature", status="confirmed",
                    modality="required", polarity="positive", evidence_ids=["S002"]), {"R002"}, {"S002"})
    with pytest.raises(ValueError, match="Duplicate"):
        _candidate(ledger, ReconciliationOperation(operation="add", omission_segment_id="S002",
                    statement="Customers can browse products.", category="feature", status="confirmed",
                    modality="required", polarity="positive", evidence_ids=["S002"]), {"R002"}, {"S002"})


def test_reconcile_batches_valid_patches_and_preserves_accepted(monkeypatch):
    ledger, report = fixture()
    original = ledger.get("R001").model_dump()
    batch = ReconciliationBatch(operations=[
        ReconciliationOperation(operation="update", requirement_id="R002", statement="Budget is $5,000.",
                                evidence_ids=["S003"]),
        ReconciliationOperation(operation="add", omission_segment_id="S002",
                                statement="Staff can update inventory.", category="feature", status="confirmed",
                                modality="required", polarity="positive", evidence_ids=["S002"]),
        ReconciliationOperation(operation="update", requirement_id="R002",
                                statement="Budget is $7,000.", evidence_ids=["S003"]),
    ])
    provider = MockGeminiProvider(reconciliations=[batch])

    def fake_verify(source, brief, requirements, *args):
        return VerificationReport(status="passed"), []

    semantic_calls = []

    async def fake_semantic(candidate, baseline, *args):
        semantic_calls.append(len(candidate.requirements))
        for item in candidate.requirements:
            item.verification.state = (VerificationState.CONTRADICTED if "$7,000" in item.statement
                                       else VerificationState.SUPPORTED)
        baseline.requirement_results = [
            RequirementVerificationResult(requirement_id=item.id, state=item.verification.state,
                                          method="fake", explanation="checked") for item in candidate.requirements]
        baseline.coverage_findings = ([] if candidate.get("R003") else report.coverage_findings)
        return baseline

    monkeypatch.setattr("app.analysis.reconciliation.verify_brief", fake_verify)
    monkeypatch.setattr("app.analysis.reconciliation.verify_ledger", fake_semantic)
    result, checked, _, warnings = asyncio.run(reconcile(
        ledger, report, [], provider=provider, source=NormalizedInput(SOURCE, SOURCE, "client"),
        spacy_source=[], regex_source=[], project_context="", settings=Settings(),
        embedder=None, nli=None, deadline=monotonic() + 10))
    assert len(warnings) == 1 and "rejected" in warnings[0]
    assert provider.reconcile_calls == 1
    assert result.get("R001").model_dump() == original
    assert result.get("R002").statement == "Budget is $5,000."
    assert result.get("R003").statement == "Staff can update inventory."
    assert checked.revision_history[0].accepted
    assert semantic_calls == [3]


def test_rejected_reconciliation_batch_leaves_original_ledger_unchanged(monkeypatch):
    ledger, report = fixture()
    original = ledger.model_dump()
    provider = MockGeminiProvider(reconciliations=[ReconciliationBatch(operations=[
        ReconciliationOperation(operation="update", requirement_id="R002",
                                statement="Budget is $6,000.", evidence_ids=["S003"]),
    ])])

    async def reject(candidate, baseline, *args):
        raise ValueError("unsupported patch")

    monkeypatch.setattr("app.analysis.reconciliation.verify_ledger", reject)
    result, _, _, warnings = asyncio.run(reconcile(
        ledger, report, [], provider=provider, source=NormalizedInput(SOURCE, SOURCE, "client"),
        spacy_source=[], regex_source=[], project_context="", settings=Settings(),
        embedder=None, nli=None, deadline=monotonic() + 10))
    assert result.model_dump() == original
    assert any("rejected" in warning for warning in warnings)


def test_slow_auxiliary_extractors_do_not_discard_gemini(monkeypatch):
    from app.analysis import pipeline

    original_run_local = pipeline.run_local

    async def slow_auxiliary(function, *args):
        if function in (pipeline.extract_spacy, pipeline.extract_regex):
            await asyncio.sleep(2)
        return await original_run_local(function, *args)

    monkeypatch.setattr(pipeline, "run_local", slow_auxiliary)
    output = AtomicExtraction(requirements=[requirement("R001", "Customers can browse products.", "S001")])
    response = asyncio.run(analyze(ClientInput(text=SOURCE), MockGeminiProvider(output),
                                   settings=Settings(semantic_mode="off", analysis_max_revisions=0,
                                                     analysis_deadline_seconds=3)))
    assert response.requirements[0].statement == "Customers can browse products."
    assert any("auxiliary extraction" in warning for warning in response.warnings)


def test_verification_deadline_after_extraction_returns_qualified_result(monkeypatch):
    from app.analysis import pipeline

    original_run_local = pipeline.run_local

    async def slow_verifier(function, *args):
        if function is pipeline.verify_brief:
            await asyncio.sleep(0.2)
        return await original_run_local(function, *args)

    monkeypatch.setattr(pipeline, "run_local", slow_verifier)
    output = AtomicExtraction(requirements=[requirement("R001", "Customers can browse products.", "S001")])
    response = asyncio.run(analyze(ClientInput(text=SOURCE), MockGeminiProvider(output),
                                   settings=Settings(semantic_mode="off", analysis_max_revisions=0,
                                                     analysis_verification_budget_seconds=0.01)))
    assert response.requirements[0].verification["state"] == "supported"
    assert response.verification.status == "limited"
    assert any("Grounding checks could not complete" in warning for warning in response.warnings)


def test_reconciliation_timeout_preserves_ledger():
    ledger, report = fixture()

    class Slow(MockGeminiProvider):
        async def reconcile(self, *args):
            await asyncio.sleep(0.1)

    settings = Settings(analysis_finalization_reserve_seconds=0,
                        analysis_reconciliation_budget_seconds=0.01)
    result, checked, _, warnings = asyncio.run(reconcile(
        ledger, report, [], provider=Slow(), source=NormalizedInput(SOURCE, SOURCE, "client"),
        spacy_source=[], regex_source=[], project_context="", settings=settings,
        embedder=None, nli=None, deadline=monotonic() + 1))
    assert result.get("R002").statement == "Budget is $7,000."
    assert checked.revision_stop_reason == "timeout" and warnings


def test_initial_extraction_timeout_is_explicit(caplog):
    caplog.set_level(logging.INFO, logger="briefready.pipeline.telemetry")
    class Slow(MockGeminiProvider):
        async def extract(self, *args):
            await asyncio.sleep(0.1)

    with pytest.raises(Exception, match="Initial extraction exceeded"):
        asyncio.run(analyze(ClientInput(text=SOURCE), Slow(),
                            settings=Settings(analysis_extraction_budget_seconds=0.01)))
    assert '"failure_type": "extraction_deadline"' in caplog.text
    assert '"analysis_status": "failed"' in caplog.text


def test_concurrent_identical_requests_share_one_extraction():
    class CountingProvider:
        model = "test-model"
        calls = 0

        async def extract(self, *args):
            self.calls += 1
            await asyncio.sleep(0.02)
            return AtomicExtraction(requirements=[requirement(
                "R001", "Customers can browse products.", "S001")])

    async def run():
        provider = CountingProvider()
        settings = Settings(semantic_mode="off", analysis_max_revisions=0)
        first, second = await asyncio.gather(
            analyze(ClientInput(text=SOURCE), provider, settings=settings, cache_scope="tenant-1:project-1"),
            analyze(ClientInput(text=SOURCE), provider, settings=settings, cache_scope="tenant-1:project-1"))
        assert provider.calls == 1
        assert first.analysis_id != second.analysis_id
        await analyze(ClientInput(text=SOURCE), provider, settings=settings,
                      cache_scope="tenant-2:project-1")
        assert provider.calls == 2

    asyncio.run(run())


def test_stream_events_are_ordered_and_keep_result_frame():
    provider = MockGeminiProvider(AtomicExtraction(requirements=[requirement(
        "R001", "Customers can browse products.", "S001")]))
    app.dependency_overrides[get_analysis_provider] = lambda: provider

    async def run():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/analyze/stream", json={"text": SOURCE})
            assert response.status_code == 200
            frames = [line.removeprefix("event: ") for line in response.text.splitlines()
                      if line.startswith("event: ")]
            assert frames[:3] == ["analysis_started", "source_processed", "extraction_completed"]
            assert frames.index("verification_completed") < frames.index("reconciliation_completed")
            assert frames[-2:] == ["result", "done"]

    try:
        asyncio.run(run())
    finally:
        app.dependency_overrides.pop(get_analysis_provider, None)


def test_shared_provider_failure_does_not_rotate_credentials():
    class Overloaded(Exception):
        status_code = 503

    async def run():
        manager = GeminiKeyManager([("first", "one"), ("second", "two")], max_retries=2,
                                   client_factory=lambda key: key)
        calls = []

        async def request(client):
            calls.append(client)
            raise Overloaded()

        with pytest.raises(GeminiServiceUnavailable) as failure:
            await manager.run(request)
        assert failure.value.category == "provider_overload"
        assert calls == ["one", "one"]

    asyncio.run(run())
