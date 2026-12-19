from app.version_tracking.contracts import (
    CanonicalLedgerSnapshot,
    CanonicalRequirementSnapshot,
    CanonicalVerificationSummary,
)
from app.version_tracking.matching import exact_match_requirements


def _req(
    sid: str,
    stmt: str,
    *,
    status: str = "confirmed",
    lifecycle: str = "active",
    superseded_by: str | None = None,
    ver_state: str = "supported",
) -> CanonicalRequirementSnapshot:
    return CanonicalRequirementSnapshot(
        stable_id=sid,
        statement=stmt,
        category="feature",
        status=status,
        lifecycle=lifecycle,
        modality="required",
        polarity="positive",
        superseded_by=superseded_by,
        verification=CanonicalVerificationSummary(state=ver_state, method="hybrid"),
    )


def test_exact_matching_stable_id_supersession_and_exact_content():
    base = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("st-1", "Support email login."),
            _req("st-2", "Budget is 50000 INR."),
            _req("st-3", "Old payment flow.", lifecycle="superseded", superseded_by="st-3b"),
            _req("st-3b", "New payment flow.", lifecycle="active"),
            _req("st-4", "Support dark mode."),
            _req("st-5", "Removed legacy export."),
        ],
    )
    target = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("st-1", "Support email login."),
            _req("st-2", "Budget is 40000 INR.", status="confirmed"),
            _req("st-3b", "UPI payment flow."),
            _req("st-4b", "Support dark mode"),  # exact content match
            _req("st-6", "Add admin dashboard."),
        ],
    )
    out = exact_match_requirements(base, target)
    by_pair = {(p.base.stable_id, p.target.stable_id): p.match_method for p in out.matched}
    assert by_pair[("st-1", "st-1")] == "stable_id"
    assert by_pair[("st-2", "st-2")] == "stable_id"
    assert by_pair[("st-3b", "st-3b")] == "stable_id"
    assert by_pair[("st-4", "st-4b")] == "exact_content"
    assert [r.stable_id for r in out.unmatched_base] == ["st-3", "st-5"]
    assert [r.stable_id for r in out.unmatched_target] == ["st-6"]

    # When st-3b was not yet matched by stable_id, explicit_supersession pairs st-3 -> st-3b
    base2 = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("st-3", "Old payment flow.", lifecycle="superseded", superseded_by="st-3b"),
            _req("st-3b", "Old payment flow.", lifecycle="superseded", superseded_by="st-3c"),
            _req("st-3c", "Placeholder", lifecycle="active"),
        ],
    )
    target2 = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[_req("st-3c", "UPI payment flow.")],
    )
    out2 = exact_match_requirements(base2, target2)
    by_pair2 = {(p.base.stable_id, p.target.stable_id): p.match_method for p in out2.matched}
    assert by_pair2[("st-3c", "st-3c")] == "stable_id"

import asyncio
import numpy as np
from app.version_tracking.matching import match_requirements


def test_semantic_matching_paraphrase_ambiguity_and_fallback():
    base = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("b1", "Customers must be able to place online orders."),
            _req("b2", "Maximum budget is 50000 INR."),
        ],
    )
    target = CanonicalLedgerSnapshot(
        project_id="p1",
        project_type="software",
        requirements=[
            _req("t1", "Customers need the ability to order products through the website."),
            _req("t2", "Maximum budget is 40000 INR."),
        ],
    )

    # 1. Missing models -> graceful degraded fallback
    no_model = asyncio.run(match_requirements(base, target, embedder=None, nli=None))
    assert no_model.semantic_available is False
    assert len(no_model.unmatched_base) == 2

    # 2. Fake semantic models -> paraphrase matched as semantic_equivalence; changed number -> semantic_clarification
    class _FakeEmbedder:
        async def embed(self, texts, deadline):
            vecs = []
            for t in texts:
                if "order" in t.casefold():
                    vecs.append([1.0, 0.0, 0.0])
                else:
                    vecs.append([0.0, 1.0, 0.0])
            return np.asarray(vecs, dtype=np.float32)

    class _FakeNLI:
        async def predict(self, pairs, deadline):
            res = []
            for prem, hyp in pairs:
                if "order" in prem.casefold() and "order" in hyp.casefold():
                    res.append({"entailment": 0.9, "contradiction": 0.02, "neutral": 0.08})
                elif "50000" in prem and "40000" in hyp:
                    res.append({"entailment": 0.8, "contradiction": 0.1, "neutral": 0.1})
                else:
                    res.append({"entailment": 0.2, "contradiction": 0.1, "neutral": 0.7})
            return res

    sem_out = asyncio.run(match_requirements(base, target, embedder=_FakeEmbedder(), nli=_FakeNLI()))
    assert sem_out.semantic_available is True
    methods = {(p.base.stable_id, p.target.stable_id): p.match_method for p in sem_out.matched}
    assert methods[("b1", "t1")] == "semantic_equivalence"
    assert methods[("b2", "t2")] == "semantic_clarification"

    # 3. Timeout fallback
    class _TimeoutEmbedder:
        async def embed(self, texts, deadline):
            raise TimeoutError("timed out")

    timed_out = asyncio.run(match_requirements(base, target, embedder=_TimeoutEmbedder(), nli=_FakeNLI()))
    assert timed_out.semantic_available is False
    assert any("timed out" in w.casefold() for w in timed_out.warnings)
