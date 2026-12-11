import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.schemas import AnalysisResponse


FIXTURE = Path(__file__).resolve().parents[2] / "shared" / "fixtures" / "analysis-website.json"


def test_health_check() -> None:
    response = TestClient(app).get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_frontend_origin_can_preflight_project_requests() -> None:
    response = TestClient(app).options(
        "/api/v1/projects",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_mock_analysis_preserves_evidence_and_dependencies() -> None:
    analysis = AnalysisResponse.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8-sig")))
    requirement_ids = {item.id for item in analysis.requirements}
    task_ids = {task.id for task in analysis.tasks}

    for item in analysis.requirements:
        for evidence in item.evidence:
            assert evidence.source_id == analysis.input.source_id
            assert analysis.input.text[evidence.start : evidence.end] == evidence.quote
    for question in analysis.questions:
        assert set(question.requirement_ids) <= requirement_ids
    for task in analysis.tasks:
        assert set(task.requirement_ids) <= requirement_ids
        assert set(task.depends_on) <= task_ids - {task.id}
