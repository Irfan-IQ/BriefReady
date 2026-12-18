from copy import deepcopy
import asyncio
import numpy as np
import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Project, User
from app.version_tracking.capture import capture_project_version
from app.version_tracking.comparison import compare_versions
from app.version_tracking.graph import build_graph
from app.project_versions import SnapshotValidationError
from test_version_tracking_snapshots import record


class FakeEmbedder:
    model_id = "fake-embedding"

    async def embed(self, texts, deadline):
        return np.asarray([[1.0, 0.0] for _ in texts], dtype=np.float32)


class FakeNLI:
    model_id = "fake-nli"

    async def predict(self, pairs, deadline):
        return [{"entailment": 0.9, "contradiction": 0.01} for _ in pairs]


class ContradictingNLI(FakeNLI):
    async def predict(self, pairs, deadline):
        return [{"entailment": 0.01, "contradiction": 0.9} for _ in pairs]


class NeutralNLI(FakeNLI):
    async def predict(self, pairs, deadline):
        return [{"entailment": 0.1, "contradiction": 0.1} for _ in pairs]


class TimeoutEmbedder(FakeEmbedder):
    async def embed(self, texts, deadline):
        raise TimeoutError


def test_directional_comparison_graph_and_intentional_revision():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(email="compare@example.com", password_hash="test")
            db.add(user)
            db.flush()
            project = Project(user_id=user.id, name="Compare", project_type="software")
            db.add(project)
            db.flush()
            original = record("budget-1")
            original["requirement"]["statement"] = "Maximum budget INR 50,000."
            base = capture_project_version(db, project, user.id, trigger="checkpoint", operation_id="base", ledger=[original])
            older = deepcopy(original)
            older["lifecycle"] = "superseded"
            older["superseded_by"] = "budget-2"
            newer = record("budget-2")
            newer["requirement"]["statement"] = "Maximum budget INR 40,000."
            newer["history"] = [{"change": "modified", "analysis_id": "run-2"}]
            added = record("dashboard")
            added["requirement"]["statement"] = "An admin dashboard is required."
            target = capture_project_version(db, project, user.id, trigger="checkpoint", operation_id="target",
                                             ledger=[older, newer, added])
            db.commit()
            result = asyncio.run(compare_versions(base, target, include_graph=True))
            assert result.summary.added == 1
            assert result.summary.superseded == 1
            assert result.summary.unresolved_conflicts == 0
            assert all(edge.source in {node.id for node in result.graph.nodes} and
                       edge.target in {node.id for node in result.graph.nodes} for edge in result.graph.edges)
            assert result.graph == build_graph(result)
            added_graph = build_graph(result, change_types={"added"})
            assert all(node.change_type == "added" for node in added_graph.nodes)
            assert not added_graph.edges
            reverse = asyncio.run(compare_versions(target, base))
            assert reverse.summary.removed == 2
            assert base.snapshot_json["requirements"][0]["statement"] == "Maximum budget INR 50,000."
            base.idempotency_key = "forged-manual"
            with pytest.raises(SnapshotValidationError):
                asyncio.run(compare_versions(base, target))
    finally:
        engine.dispose()


def test_review_conflict_requires_evidence_and_remains_separate_from_changes():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(email="conflict@example.com", password_hash="test")
            db.add(user)
            db.flush()
            project = Project(user_id=user.id, name="Conflict", project_type="software")
            db.add(project)
            db.flush()
            old = record("budget-1")
            old["requirement"]["statement"] = "Budget INR 50,000."
            base = capture_project_version(db, project, user.id, trigger="checkpoint", operation_id="base", ledger=[old])
            newer = record("budget-2")
            newer["requirement"]["statement"] = "Budget INR 40,000."
            newer["lifecycle"] = "review"
            newer["conflicts_with"] = ["budget-1"]
            target = capture_project_version(db, project, user.id, trigger="checkpoint", operation_id="target",
                                             ledger=[old, newer])
            result = asyncio.run(compare_versions(base, target, include_graph=True))
            assert result.summary.unresolved_conflicts == 1
            assert result.conflicts[0].classification == "unresolved"
            assert any(edge.relationship == "potential_conflict" for edge in result.graph.edges)
    finally:
        engine.dispose()


def test_semantic_equivalence_requires_nli_and_matching_numbers():
    from app.version_tracking.matching import align_requirements
    from app.version_tracking.snapshots import build_snapshot

    a = record("a")
    b = record("b")
    a["requirement"]["statement"] = "The catalogue must support online ordering."
    b["requirement"]["statement"] = "Online ordering is required in the catalogue."
    left = build_snapshot("p", "software", [a]).requirements
    right = build_snapshot("p", "software", [b]).requirements
    matches, old, new, state, _, _ = asyncio.run(align_requirements(left, right, FakeEmbedder(), FakeNLI()))
    assert len(matches) == 1 and matches[0].method == "semantic_equivalence"
    assert state == "available" and not old and not new
    b["requirement"]["statement"] = "Online ordering for 40 items is required."
    right = build_snapshot("p", "software", [b]).requirements
    matches, old, new, _, _, _ = asyncio.run(align_requirements(left, right, FakeEmbedder(), FakeNLI()))
    assert not matches and len(old) == len(new) == 1
    b["requirement"]["statement"] = "An admin dashboard is required."
    right = build_snapshot("p", "software", [b]).requirements
    matches, old, new, _, _, _ = asyncio.run(align_requirements(left, right, FakeEmbedder(), FakeNLI()))
    assert not matches and len(old) == len(new) == 1


def test_semantic_conflict_needs_shared_subject_and_supported_evidence():
    from app.version_tracking.conflicts import detect_semantic_conflicts
    from app.version_tracking.snapshots import build_snapshot

    a = record("a")
    b = record("b")
    a["requirement"]["statement"] = "Budget is INR 50,000."
    b["requirement"]["statement"] = "Budget is INR 40,000."
    snapshot = build_snapshot("p", "software", [a, b])
    found, warning = asyncio.run(detect_semantic_conflicts(snapshot, [], FakeEmbedder(), ContradictingNLI(), 1.0))
    assert len(found) == 1 and found[0].classification == "unresolved" and warning is None
    b["requirement"]["statement"] = "Enable user authentication."
    snapshot = build_snapshot("p", "software", [a, b])
    found, _ = asyncio.run(detect_semantic_conflicts(snapshot, [], FakeEmbedder(), ContradictingNLI(), 1.0))
    assert not found
    b["requirement"]["statement"] = "Maximum budget INR 40,000."
    a["requirement"]["statement"] = "Maximum budget INR 50,000."
    snapshot = build_snapshot("p", "software", [a, b])
    found, _ = asyncio.run(detect_semantic_conflicts(snapshot, [], FakeEmbedder(), ContradictingNLI(), 1.0))
    assert not found


def test_semantic_timeout_ambiguity_and_candidate_bound():
    from app.version_tracking.matching import align_requirements
    from app.version_tracking.snapshots import build_snapshot

    a, b = record("a"), record("b")
    a["requirement"]["statement"] = "Online ordering is required."
    b["requirement"]["statement"] = "Ordering online is required."
    left = build_snapshot("p", "software", [a]).requirements
    right = build_snapshot("p", "software", [b]).requirements
    _, old, new, status, warnings, _ = asyncio.run(align_requirements(left, right, TimeoutEmbedder(), FakeNLI()))
    assert status == "timed_out" and len(old) == len(new) == 1 and warnings
    _, _, _, status, _, uncertain = asyncio.run(align_requirements(left, right, FakeEmbedder(), NeutralNLI()))
    assert status == "available" and uncertain == {"a", "b"}
    split = record("c")
    split["requirement"]["statement"] = "Online ordering for customers is required."
    split_right = build_snapshot("p", "software", [b, split]).requirements
    matches, _, _, _, _, uncertain = asyncio.run(align_requirements(left, split_right, FakeEmbedder(), FakeNLI()))
    assert not matches and {"a", "b", "c"} <= uncertain
    many_old = [record(f"old-{i}") for i in range(17)]
    many_new = [record(f"new-{i}") for i in range(17)]
    for i, item in enumerate(many_old + many_new):
        item["requirement"]["statement"] = f"Requirement {i} is required."
    _, _, _, status, _, _ = asyncio.run(align_requirements(
        build_snapshot("p", "software", many_old).requirements,
        build_snapshot("p", "software", many_new).requirements, FakeEmbedder(), FakeNLI()))
    assert status == "bounded"


def test_status_and_verification_transitions_are_explicit_flags():
    from app.version_tracking.comparison import _classify
    from app.version_tracking.matching import Match
    from app.version_tracking.snapshots import build_snapshot

    old = record()
    old["requirement"]["status"] = "unclear"
    old["requirement"]["verification"] = {"state": "uncertain"}
    new = record()
    old_item = build_snapshot("p", "software", [old]).requirements[0]
    new_item = build_snapshot("p", "software", [new]).requirements[0]
    clarified = _classify(Match(old_item, new_item, "stable_id"))
    assert clarified.change_type == "clarified"
    assert {"status", "verification"} <= set(clarified.flags)
    old["requirement"]["status"] = "confirmed"
    changed_verification = _classify(Match(build_snapshot("p", "software", [old]).requirements[0],
                                           new_item, "stable_id"))
    assert changed_verification.change_type == "modified"
    assert changed_verification.flags == ["verification"]
    old["lifecycle"] = "review"
    new["lifecycle"] = "rejected"
    rejected = _classify(Match(build_snapshot("p", "software", [old]).requirements[0],
                               build_snapshot("p", "software", [new]).requirements[0], "stable_id"))
    assert rejected.change_type == "rejected" and "lifecycle" in rejected.flags
