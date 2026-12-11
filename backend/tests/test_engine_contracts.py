import pytest
from pydantic import ValidationError

from app.engines.contracts import ClarificationWeights, TechnologyRecommendationInput, TechnologyWeights
from app.schemas import TechnologyStackCandidate


def test_weight_vectors_cannot_disable_every_criterion() -> None:
    with pytest.raises(ValidationError):
        ClarificationWeights(business_impact=0, dependency_blocking=0, urgency=0, scope_ambiguity=0, rework_risk=0)
    with pytest.raises(ValidationError):
        TechnologyWeights(fast_deployment=0, scalability=0, execution_speed=0)


def test_non_software_project_cannot_receive_stack_candidates() -> None:
    candidate = TechnologyStackCandidate(id="s1", name="React", rationale="Example", score=None)
    with pytest.raises(ValidationError):
        TechnologyRecommendationInput(project_type="other", requirements=[], rule_candidates=[candidate])
