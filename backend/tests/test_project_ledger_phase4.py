import asyncio

import numpy as np

from app.analysis.identity import assign_stable_ids
from app.analysis.project_ledger import (ProjectRequirementRecord, project_outputs,
                                         resolve_project_requirement, update_project_ledger)
from app.schemas import AnalysisResponse, ClientInput, ExtractedRequirement, SourceEvidence


def requirement(id, statement, *, polarity="positive", modality="required", state="supported"):
    return ExtractedRequirement(id=id, category="feature", statement=statement, status="confirmed",
                                confidence=0.8, modality=modality, polarity=polarity,
                                verification={"state": state},
                                evidence=[SourceEvidence(source_id="client", quote=statement,
                                                         start=0, end=len(statement))])


def response(analysis_id, text, requirements, previous=None):
    result = AnalysisResponse(analysis_id=analysis_id, input=ClientInput(text=text),
                              requirements=requirements, extractor_results=[], questions=[], tasks=[],
                              stack_candidates=[], brief_markdown="")
    return assign_stable_ids(result, previous or [], "project")


def test_unrelated_accepted_records_survive_incremental_update():
    first = response("run1", "Order and booking", [requirement("a", "Customers place online orders."),
                                                    requirement("b", "Customers book appointments.")])
    original, _, _ = asyncio.run(update_project_ledger([], first))
    later = response("run2", "Customers book appointments.", [requirement("c", "Customers book appointments.")], [first])
    updated, _, remap = asyncio.run(update_project_ledger(original, later))
    assert len(updated) == 2
    assert remap["c"] == first.requirements[1].stable_id
    assert updated[0] == original[0]
    assert len(updated[1]["history"]) == 2


def test_ambiguous_scope_change_requires_review_and_preserves_old():
    first = response("run1", "Customers place online orders.", [requirement("a", "Customers place online orders.")])
    original, _, _ = asyncio.run(update_project_ledger([], first))
    later = response("run2", "No online ordering.", [requirement("b", "No online ordering.",
                                                                     polarity="negative", modality="prohibited")], [first])
    updated, warnings, _ = asyncio.run(update_project_ledger(original, later))
    assert len(updated) == 2
    assert updated[0]["lifecycle"] == "active"
    assert updated[1]["lifecycle"] == "review"
    assert warnings
    outputs = project_outputs("project", "Shop", "software", updated)
    assert "Customers place online orders." in outputs["brief_markdown"]
    assert "No online ordering." in outputs["brief_markdown"]
    assert outputs["questions"]
    assert not any("No online ordering." in task["title"] for task in outputs["tasks"])


def test_semantically_equivalent_paraphrase_reuses_identity():
    class Embedder:
        async def embed(self, texts, deadline):
            return np.asarray([[1.0, 0.0] for _ in texts])

    class NLI:
        async def predict(self, pairs, deadline):
            return [{"entailment": 0.95, "contradiction": 0.02, "neutral": 0.03} for _ in pairs]

    first = response("run1", "Customers place online orders.", [requirement("a", "Customers place online orders.")])
    original, _, _ = asyncio.run(update_project_ledger([], first))
    later = response("run2", "Customers can order products online.",
                     [requirement("b", "Customers can order products online.")], [first])
    updated, _, remap = asyncio.run(update_project_ledger(original, later, Embedder(), NLI()))
    assert len(updated) == 1
    assert remap["b"] == first.requirements[0].stable_id
    record = ProjectRequirementRecord.model_validate(updated[0])
    assert len(record.history) == 2


def test_owner_review_accepts_change_and_supersedes_only_conflicting_record():
    first = response("run1", "Initial", [requirement("a", "Customers place online orders."),
                                         requirement("b", "Customers book appointments.")])
    original, _, _ = asyncio.run(update_project_ledger([], first))
    later = response("run2", "No online ordering.", [requirement("c", "No online ordering.",
                                                                    polarity="negative", modality="prohibited")], [first])
    review, _, _ = asyncio.run(update_project_ledger(original, later))
    changed = resolve_project_requirement(review, later.requirements[0].stable_id, "accept", 1, "owner")
    assert [item["lifecycle"] for item in changed] == ["superseded", "active", "active"]
    assert changed[0]["superseded_by"] == later.requirements[0].stable_id
    assert changed[1] == original[1]
    outputs = project_outputs("p", "Shop", "software", changed)
    assert "No online ordering." in outputs["brief_markdown"]
    assert "Customers place online orders." not in outputs["brief_markdown"]


def test_owner_review_rejects_change_without_touching_accepted_records():
    first = response("run1", "Initial", [requirement("a", "Customers place online orders.")])
    original, _, _ = asyncio.run(update_project_ledger([], first))
    later = response("run2", "No online ordering.", [requirement("c", "No online ordering.",
                                                                    polarity="negative", modality="prohibited")], [first])
    review, _, _ = asyncio.run(update_project_ledger(original, later))
    changed = resolve_project_requirement(review, later.requirements[0].stable_id, "reject", 1, "owner")
    assert changed[0] == original[0]
    assert changed[1]["lifecycle"] == "rejected"
