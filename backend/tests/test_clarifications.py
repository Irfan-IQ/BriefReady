from fastapi.testclient import TestClient

from app.engines.clarifications import rank_clarifications, rerank_clarifications
from app.engines.contracts import ClarificationRankingInput, ClarificationWeights
from app.main import app
from app.schemas import ClarificationQuestion, ExtractedRequirement, RequirementCategory, RequirementStatus, SourceEvidence


def _question(id: str, text: str, ambiguity: str = "missing", blocking: bool = False,
              requirement_ids: list[str] | None = None, priority: int = 2) -> ClarificationQuestion:
    return ClarificationQuestion(
        id=id, question=text, priority=priority, requirement_ids=requirement_ids or [],
        reason="", ambiguity=ambiguity, blocking=blocking, suggested_format=None,
    )


def test_empty_question_list_returns_empty_ranking() -> None:
    result = rank_clarifications(ClarificationRankingInput(questions=[]))
    assert result.ranked == []
    assert result.warnings == []


def test_single_question_is_rank_one_without_crashing() -> None:
    result = rank_clarifications(ClarificationRankingInput(questions=[_question("q1", "What is the budget?")]))
    assert len(result.ranked) == 1
    assert result.ranked[0].rank == 1
    assert result.ranked[0].score == 1.0
    assert result.ranked[0].priority_category == "high"


def test_blocking_conflict_about_budget_ranks_above_style_question() -> None:
    questions = [
        _question("q1", "Which colour do you prefer?", ambiguity="unclear", blocking=False),
        _question("q2", "What is the budget for this work?", ambiguity="missing", blocking=True, requirement_ids=["r1", "r2"]),
    ]
    result = rank_clarifications(ClarificationRankingInput(questions=questions))
    first = result.ranked[0]
    assert first.question_id == "q2"
    assert first.rank == 1
    assert first.score > result.ranked[1].score


def test_identical_scores_fall_back_to_input_order_with_warning() -> None:
    questions = [
        _question("qA", "Clarify first thing?", ambiguity="missing", blocking=False),
        _question("qB", "Clarify first thing?", ambiguity="missing", blocking=False),
    ]
    result = rank_clarifications(ClarificationRankingInput(questions=questions))
    assert [item.question_id for item in result.ranked] == ["qA", "qB"]
    assert any("identical" in warning for warning in result.warnings)


def test_zero_variance_column_is_reported_and_does_not_influence_order() -> None:
    questions = [
        _question("q1", "What is the budget?", ambiguity="missing", blocking=True, requirement_ids=["r1"]),
        _question("q2", "What acceptance criteria apply?", ambiguity="missing", blocking=True, requirement_ids=["r2"]),
    ]
    # Weight only scope_ambiguity which is identical for both ("missing") → zero variance column.
    weights = ClarificationWeights(
        business_impact=0, dependency_blocking=0, urgency=0, scope_ambiguity=1.0, rework_risk=0,
    )
    result = rank_clarifications(ClarificationRankingInput(questions=questions, weights=weights))
    assert any("Zero variance" in warning for warning in result.warnings)


def test_reranking_without_gemini_changes_order_with_new_weights() -> None:
    questions = [
        _question("q1", "What is the budget?", ambiguity="missing", blocking=True, requirement_ids=["r1"]),
        _question("q2", "What is the exact delivery date, including the year?", ambiguity="missing", blocking=True, requirement_ids=["r2"]),
    ]
    requirements = [
        ExtractedRequirement(
            id="r1", category=RequirementCategory.CONSTRAINT, statement="Budget missing",
            status=RequirementStatus.MISSING, confidence=1.0, evidence=[],
        ),
        ExtractedRequirement(
            id="r2", category=RequirementCategory.DEADLINE, statement="Deadline missing",
            status=RequirementStatus.MISSING, confidence=1.0, evidence=[],
        ),
    ]
    urgency_heavy = ClarificationWeights(
        business_impact=0, dependency_blocking=0, urgency=1.0, scope_ambiguity=0, rework_risk=0,
    )
    result = rerank_clarifications(questions, requirements, urgency_heavy, source_text="Launch ASAP.")
    assert result.ranked[0].question_id == "q2"


def test_invalid_weights_rejected_by_pydantic() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ClarificationWeights(business_impact=0, dependency_blocking=0, urgency=0, scope_ambiguity=0, rework_risk=0)


def test_standalone_rank_endpoint_returns_ordered_results() -> None:
    client = TestClient(app)
    payload = {
        "questions": [
            {"id": "q1", "question": "Which colour?", "priority": 3, "requirement_ids": [],
             "reason": "", "ambiguity": "unclear", "blocking": False, "suggested_format": None},
            {"id": "q2", "question": "What is the budget for this work?", "priority": 1, "requirement_ids": ["r1"],
             "reason": "", "ambiguity": "missing", "blocking": True, "suggested_format": None},
        ],
        "requirements": [],
    }
    response = client.post("/api/v1/clarifications/rank", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["ranked"][0]["question_id"] == "q2"
    assert body["ranked"][0]["rank"] == 1
    assert body["ranked"][0]["priority_category"] in {"high", "medium"}


def test_ranked_result_includes_weights_criterion_scores_and_explanation() -> None:
    result = rank_clarifications(ClarificationRankingInput(questions=[
        _question("q1", "What is the budget?", ambiguity="missing", blocking=True, requirement_ids=["r1"]),
        _question("q2", "Which colour?", ambiguity="unclear"),
    ]))
    first = result.ranked[0]
    assert set(first.weights.keys()) == {"business_impact", "dependency_blocking", "urgency", "scope_ambiguity", "rework_risk"}
    assert set(first.criterion_scores.keys()) == set(first.weights.keys())
    assert first.explanation
    assert abs(sum(first.weights.values()) - 1.0) < 1e-6
