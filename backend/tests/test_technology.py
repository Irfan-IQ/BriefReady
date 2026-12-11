import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.engines.contracts import TechnologyRecommendationInput, TechnologyWeights
from app.engines.technology import generate_rule_candidates, rank_candidates, rerank_candidates
from app.main import app
from app.schemas import ExtractedRequirement, RequirementCategory, RequirementStatus, SourceEvidence, TechnologyComponent, TechnologyStackCandidate


def _confirmed(id: str, statement: str, category: RequirementCategory = RequirementCategory.FEATURE) -> ExtractedRequirement:
    return ExtractedRequirement(
        id=id, category=category, statement=statement, status=RequirementStatus.CONFIRMED,
        confidence=0.9, evidence=[SourceEvidence(source_id="client_request", quote=statement[:10], start=0, end=min(10, len(statement)))],
    )


def test_non_software_project_gets_no_candidates_with_warning() -> None:
    result = rank_candidates(TechnologyRecommendationInput(project_type="other", requirements=[]))
    assert result.ranked_candidates == []
    assert any("software projects" in warning for warning in result.warnings)


def test_rule_based_candidates_match_web_requirements() -> None:
    requirements = [
        _confirmed("r1", "Build a website with user accounts and login"),
        _confirmed("r2", "Users upload image files to their gallery"),
    ]
    candidates = generate_rule_candidates(TechnologyRecommendationInput(
        project_type="software", requirements=requirements,
    ))
    assert candidates
    assert all(candidate.source == "rule" for candidate in candidates)
    assert all(candidate.components for candidate in candidates)


def test_duplicate_stack_components_are_deduplicated_with_warning() -> None:
    components = [TechnologyComponent(role="frontend", name="React", description=""),
                  TechnologyComponent(role="backend", name="FastAPI", description="")]
    a = TechnologyStackCandidate(id="a", name="A", rationale="", components=components)
    b = TechnologyStackCandidate(id="b", name="B", rationale="", components=components)
    result = rank_candidates(TechnologyRecommendationInput(
        project_type="software", rule_candidates=[a, b],
    ))
    assert len(result.ranked_candidates) == 1
    assert any("duplicate" in warning.casefold() for warning in result.warnings)


def test_invalid_weights_rejected() -> None:
    with pytest.raises(ValidationError):
        TechnologyWeights(dev_speed=0, deployment_simplicity=0, scalability=0, cost_efficiency=0, maintainability=0, team_familiarity=0)


def test_reranking_changes_order_without_regeneration() -> None:
    react_fastapi = TechnologyStackCandidate(
        id="a", name="React + FastAPI + PostgreSQL",
        rationale="",
        components=[
            TechnologyComponent(role="frontend", name="React", description=""),
            TechnologyComponent(role="backend", name="FastAPI", description=""),
            TechnologyComponent(role="database", name="PostgreSQL", description=""),
        ],
    )
    sqlite_mvp = TechnologyStackCandidate(
        id="b", name="React + FastAPI + SQLite",
        rationale="",
        components=[
            TechnologyComponent(role="frontend", name="React", description=""),
            TechnologyComponent(role="backend", name="FastAPI", description=""),
            TechnologyComponent(role="database", name="SQLite", description=""),
        ],
    )
    scalable = TechnologyWeights(dev_speed=0, deployment_simplicity=0, scalability=1.0, cost_efficiency=0, maintainability=0, team_familiarity=0)
    fastest = TechnologyWeights(dev_speed=1.0, deployment_simplicity=0, scalability=0, cost_efficiency=0, maintainability=0, team_familiarity=0)

    scaled = rerank_candidates([react_fastapi, sqlite_mvp], scalable)
    fast = rerank_candidates([react_fastapi, sqlite_mvp], fastest)
    assert scaled.ranked_candidates[0].name == "React + FastAPI + PostgreSQL"
    assert fast.ranked_candidates[0].name == "React + FastAPI + SQLite"


def test_team_familiarity_overrides_default_criterion_score() -> None:
    candidate = TechnologyStackCandidate(
        id="a", name="React + FastAPI",
        rationale="",
        components=[
            TechnologyComponent(role="frontend", name="React", description=""),
            TechnologyComponent(role="backend", name="FastAPI", description=""),
        ],
    )
    weights = TechnologyWeights(dev_speed=0, deployment_simplicity=0, scalability=0, cost_efficiency=0, maintainability=0, team_familiarity=1.0)
    familiar = rerank_candidates([candidate], weights, {"React": 1.0, "FastAPI": 1.0})
    unknown = rerank_candidates([candidate], weights, {"React": 0.1, "FastAPI": 0.1})
    assert familiar.ranked_candidates[0].score is not None
    assert unknown.ranked_candidates[0].score is not None
    assert familiar.ranked_candidates[0].score > unknown.ranked_candidates[0].score


def test_ranked_candidate_includes_alternatives_and_criterion_scores() -> None:
    requirements = [_confirmed("r1", "Build a website with login and chat")]
    result = rank_candidates(TechnologyRecommendationInput(
        project_type="software", requirements=requirements,
    ))
    assert result.ranked_candidates
    top = result.ranked_candidates[0]
    assert top.score is not None
    assert set(top.criterion_scores.keys()) == {"dev_speed", "deployment_simplicity", "scalability", "cost_efficiency", "maintainability", "team_familiarity"}
    assert top.alternatives != []


def test_technology_rank_endpoint_returns_sorted_candidates() -> None:
    client = TestClient(app)
    response = client.post("/api/v1/technology/rank", json={
        "project_type": "software",
        "requirements": [{
            "id": "r1", "category": "feature",
            "statement": "Build a website with login",
            "status": "confirmed", "confidence": 0.9,
            "evidence": [{"source_id": "client_request", "quote": "Build a we", "start": 0, "end": 10}],
        }],
    })
    assert response.status_code == 200
    body = response.json()
    assert body["ranked_candidates"]
    scores = [candidate["score"] for candidate in body["ranked_candidates"]]
    assert scores == sorted(scores, reverse=True)
