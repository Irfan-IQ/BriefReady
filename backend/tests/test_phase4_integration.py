from app.analysis.clarification_integration import deduplicate_semantically, final_questions
from app.analysis.capabilities import semantic_capabilities
from app.analysis.identity import assign_stable_ids
from app.analysis.ledger import AtomicExtraction, AtomicRequirement, Modality, VerificationState, build_ledger
from app.analysis.render import render_brief
from app.analysis.segments import segment_source
from app.engines.action_brief import generate_action_brief
from app.engines.contracts import ActionBriefInput, TechnologyRecommendationInput
from app.engines.technology import _detect_tags, rank_candidates
from app.schemas import (AnalysisResponse, ClientInput, ClarificationQuestion, ExtractedRequirement,
                         RequirementCategory, RequirementStatus, SourceEvidence, VerificationReport)


def req(id, text, *, polarity="positive", modality="required", state="supported", status="confirmed"):
    return ExtractedRequirement(
        id=id, category=RequirementCategory.FEATURE, statement=text, status=status,
        confidence=0.8, evidence=[SourceEvidence(source_id="source", quote=text, start=0, end=len(text))],
        polarity=polarity, modality=modality, verification={"state": state, "method": "test", "issues": []},
    )


def response(requirements, analysis_id="run"):
    return AnalysisResponse(analysis_id=analysis_id, input=ClientInput(text="source"),
                            requirements=requirements, extractor_results=[], questions=[], tasks=[],
                            stack_candidates=[], brief_markdown="")


def test_exclusions_and_unsupported_claims_do_not_create_tasks_or_auth_tags():
    requirements = [req("r1", "No customer accounts are required.", polarity="negative", modality="prohibited"),
                    req("r2", "Customers can sign in with Google.", state="unsupported")]
    tasks = generate_action_brief(ActionBriefInput(requirements=requirements)).ordered_tasks
    assert not any("authentication" in task.title.casefold() for task in tasks)
    assert "auth" not in _detect_tags(requirements)
    assert all("auth" not in [part.role for part in stack.components]
               for stack in rank_candidates(TechnologyRecommendationInput(requirements=requirements)).ranked_candidates)


def test_generic_task_preserves_unmatched_verified_capability():
    tasks = generate_action_brief(ActionBriefInput(requirements=[req("r1", "Staff replenish sold-out products.")])).ordered_tasks
    assert any("r1" in task.requirement_ids for task in tasks)


def test_blocking_question_attaches_to_affected_task_only():
    requirements = [req("r1", "Customers can book appointments."), req("r2", "Show a page for staff.")]
    question = ClarificationQuestion(id="q1", question="What is the cancellation rule?", priority=1,
                                     requirement_ids=["r1"], blocking=True)
    tasks = generate_action_brief(ActionBriefInput(requirements=requirements, questions=[question]))
    attached = [task for task in tasks.tasks if "q1" in task.blocking_clarification_ids]
    assert attached and all("r1" in task.requirement_ids for task in attached)


def test_verification_gates_confirmed_brief_and_generates_review_question():
    text = "Customers can sign in with Google."
    segments = segment_source(text, "source")
    ledger, _ = build_ledger(AtomicExtraction(requirements=[AtomicRequirement(
        id="r1", statement=text, category="feature", status="confirmed", modality=Modality.REQUIRED,
        polarity="positive", evidence_ids=[segments[0].id],
    )]), segments)
    assert "## Functional requirements" not in render_brief(ledger)
    ledger.requirements[0].verification.state = VerificationState.SUPPORTED
    assert "## Functional requirements" in render_brief(ledger)
    public = ledger.public_requirements()
    public[0].verification["state"] = "uncertain"
    assert any(q.requirement_ids == ["r1"] for q in final_questions(public, [], VerificationReport()))


def test_exact_cross_run_identity_reused_and_changed_constraint_requires_review():
    old = assign_stable_ids(response([req("r1", "Deliver within 5 days.")], "old"), [], "project")
    same = assign_stable_ids(response([req("r7", "Deliver within 5 days.")], "new"), [old], "project")
    changed = assign_stable_ids(response([req("r8", "Deliver within 7 days.")], "later"), [old], "project")
    assert old.requirements[0].stable_id == same.requirements[0].stable_id
    assert same.requirements[0].change_type == "unchanged"
    assert changed.requirements[0].stable_id != old.requirements[0].stable_id
    assert changed.requirements[0].change_type == "possible_change"
    old_order = assign_stable_ids(response([req("r1", "Customers must be able to place orders online.")], "order-old"), [], "project")
    removed = assign_stable_ids(response([req("r2", "Remove online ordering.", polarity="negative",
                                              modality="prohibited")], "order-new"), [old_order], "project")
    assert removed.requirements[0].change_type == "possible_change"


def test_semantic_candidate_retrieval_respects_scope():
    import asyncio
    import numpy as np

    class FakeEmbedder:
        async def embed(self, texts, deadline):
            return np.asarray([[1.0, 0.0] if "inventory" in text.casefold() or "replenish" in text.casefold()
                               else [0.0, 1.0] for text in texts])

    supported = req("r1", "Staff replenish sold-out products.")
    excluded = req("r2", "Do not replenish sold-out products.", polarity="negative", modality="prohibited")
    task_matches, tech_tags = asyncio.run(semantic_capabilities([supported, excluded], FakeEmbedder(), 1))
    assert "Manage inventory" in task_matches["r1"]
    assert "r2" not in task_matches and "r2" not in tech_tags


def test_mandatory_auth_and_mobile_filter_incompatible_stacks():
    auth_result = rank_candidates(TechnologyRecommendationInput(requirements=[req("r1", "Customers sign in.")]))
    assert auth_result.ranked_candidates
    assert all(any(component.role == "auth" for component in stack.components)
               for stack in auth_result.ranked_candidates)
    mobile_result = rank_candidates(TechnologyRecommendationInput(requirements=[req("r2", "Build an Android mobile app.")]))
    assert mobile_result.ranked_candidates
    assert all(any(component.role == "mobile" for component in stack.components)
               for stack in mobile_result.ranked_candidates)


def test_saved_brief_origin_is_derived_from_version_number():
    from datetime import datetime, timezone
    from app.platform_schemas import BriefVersionRead

    base = {"id": "v", "analysis_run_id": "run", "content": "Brief",
            "created_at": datetime.now(timezone.utc)}
    assert BriefVersionRead(**base, version=1).origin == "generated"
    assert BriefVersionRead(**base, version=2).origin == "user_authored"


def test_semantic_question_dedup_preserves_distinct_decisions():
    import asyncio
    import numpy as np

    class Embedder:
        async def embed(self, texts, deadline):
            return np.asarray([[1.0, 0.0] for _ in texts])

    questions = [ClarificationQuestion(id="q1", question="Which payment provider should we use?",
                                       priority=1, requirement_ids=["r1"], ambiguity="unclear"),
                 ClarificationQuestion(id="q2", question="What payment provider should we use?",
                                       priority=1, requirement_ids=["r1"], ambiguity="unclear"),
                 ClarificationQuestion(id="q3", question="Should payments happen online?",
                                       priority=1, requirement_ids=["r1"], ambiguity="unclear")]
    result = asyncio.run(deduplicate_semantically(questions, Embedder(), 1))
    assert [item.id for item in result] == ["q1", "q3"]
