"""Two project analyses through Option B and immutable version comparison."""

from fastapi.testclient import TestClient
import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.ledger import AtomicExtraction, AtomicRequirement, Modality
from app.analysis.segments import segment_source
from app.db import Base, get_db
from app.dependencies import get_analysis_provider
from app.main import app
from app.models import AnalysisRun, Project
from app.routes.project_versions import _comparison_cache
from app.schemas import RequirementCategory, RequirementStatus


def test_two_analysis_versions_preserve_scope_and_intentional_budget_revision(monkeypatch):
    class Embeddings:
        async def embed(self, texts, deadline):
            return np.ones((len(texts), 4), dtype=np.float32)

    class NLI:
        async def predict(self, pairs, deadline):
            results = []
            for a, b in pairs:
                old_new_budget = ("maximum budget is inr 50,000" in a.casefold() and
                                  "maximum budget is inr 40,000" in b.casefold()) or (
                                  "maximum budget is inr 40,000" in a.casefold() and
                                  "maximum budget is inr 50,000" in b.casefold())
                results.append({"entailment": 0.02 if old_new_budget else 0.9,
                                "contradiction": 0.9 if old_new_budget else 0.02,
                                "neutral": 0.08})
            return results

    monkeypatch.setattr("app.analysis.pipeline.get_semantic_models", lambda _s: (Embeddings(), NLI()))
    monkeypatch.setattr("app.routes.platform.get_semantic_models", lambda _s: (Embeddings(), NLI()))

    initial = ("User authentication is required. A product catalogue is required. "
               "Online ordering is required. Maximum budget is INR 50,000. Payment method is undecided.")
    followup = ("Change maximum budget to INR 40,000 instead of INR 50,000. "
                "UPI payment is required. Add an admin dashboard. Mobile support is undecided.")

    def extraction(text, definitions):
        segments = segment_source(text, "client_request")
        requirements = []
        for index, (needle, statement, category, status) in enumerate(definitions, 1):
            segment = next(item for item in segments if needle in item.text)
            requirements.append(AtomicRequirement(
                id=f"r{index}", statement=statement, category=category, status=status,
                modality=Modality.REQUIRED if status == RequirementStatus.CONFIRMED else Modality.UNDECIDED,
                polarity="positive", evidence_ids=[segment.id]))
        return AtomicExtraction(title="Online Store", objective="Build online store", requirements=requirements)

    first = extraction(initial, [
        ("authentication", "User authentication is required.", RequirementCategory.FEATURE, RequirementStatus.CONFIRMED),
        ("catalogue", "A product catalogue is required.", RequirementCategory.FEATURE, RequirementStatus.CONFIRMED),
        ("Online ordering", "Online ordering is required.", RequirementCategory.FEATURE, RequirementStatus.CONFIRMED),
        ("Maximum budget", "Maximum budget is INR 50,000.", RequirementCategory.CONSTRAINT, RequirementStatus.CONFIRMED),
        ("Payment method", "Payment method is undecided.", RequirementCategory.FEATURE, RequirementStatus.UNCLEAR),
    ])
    second = extraction(followup, [
        ("Change maximum", "Maximum budget is INR 40,000.", RequirementCategory.CONSTRAINT, RequirementStatus.CONFIRMED),
        ("UPI payment", "UPI payment is required.", RequirementCategory.FEATURE, RequirementStatus.CONFIRMED),
        ("admin dashboard", "An admin dashboard is required.", RequirementCategory.FEATURE, RequirementStatus.CONFIRMED),
        ("Mobile support", "Mobile support is undecided.", RequirementCategory.FEATURE, RequirementStatus.UNCLEAR),
    ])
    state = {"extraction": first}

    class Provider(MockGeminiProvider):
        async def extract(self, markdown, project_context=""):
            return state["extraction"]

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_analysis_provider] = lambda: Provider()
    try:
        with TestClient(app) as client:
            assert client.post("/auth/signup", json={"email": "version-e2e@example.com", "password": "Password123!"}).status_code == 201
            project_id = client.post("/api/v1/projects", json={"name": "Store", "project_type": "software"}).json()["id"]
            chat_id = client.post(f"/api/v1/projects/{project_id}/chats", json={"title": "Initial"}).json()["id"]
            analyses = f"/api/v1/projects/{project_id}/chats/{chat_id}/analyses"
            response = client.post(analyses, json={"text": initial})
            assert response.status_code == 201, response.text
            first_run_id = response.json()["id"]
            with Session(engine) as db:
                first_run_json = db.get(AnalysisRun, first_run_id).response_json
            versions_url = f"/api/v1/projects/{project_id}/versions"
            baseline = client.get(versions_url).json()["items"]
            assert len(baseline) == 1
            first_detail = client.get(f"{versions_url}/{baseline[0]['id']}").json()
            state["extraction"] = second
            followup_chat_id = client.post(f"/api/v1/projects/{project_id}/chats",
                                           json={"title": "Scope revision"}).json()["id"]
            response = client.post(f"/api/v1/projects/{project_id}/chats/{followup_chat_id}/analyses",
                                   json={"text": followup})
            assert response.status_code == 201, response.text
            versions = client.get(versions_url).json()["items"]
            assert len(versions) == 2
            comparison = client.post(f"{versions_url}/compare", json={
                "base_version_id": baseline[0]["id"], "target_version_id": versions[0]["id"], "include_graph": True})
            assert comparison.status_code == 200, comparison.text
            data = comparison.json()
            assert data["summary"]["common"] >= 3
            assert data["summary"]["added"] >= 1
            assert data["summary"]["unresolved_conflicts"] == 0
            assert any(change["change_type"] in {"modified", "superseded"} and
                       change["base"] and "50,000" in change["base"]["statement"] and
                       change["target"] and "40,000" in change["target"]["statement"]
                       for change in data["changes"]), [(change["change_type"],
                        change["base"]["statement"] if change["base"] else None,
                        change["target"]["statement"] if change["target"] else None)
                        for change in data["changes"]]
            assert any("Budget changed from INR 50,000 to INR 40,000." == change["explanation"]
                       for change in data["changes"])
            assert any(change["target"] and "admin dashboard" in change["target"]["statement"].casefold()
                       for change in data["changes"])
            assert client.get(f"{versions_url}/{baseline[0]['id']}").json() == first_detail
            with Session(engine) as db:
                assert db.get(AnalysisRun, first_run_id).response_json == first_run_json
                project = db.get(Project, project_id)
                live_before = project.requirement_ledger
            assert client.post(f"{versions_url}/compare", json={
                "base_version_id": baseline[0]["id"], "target_version_id": versions[0]["id"],
                "include_graph": True}).json() == data
            with Session(engine) as db:
                assert db.get(Project, project_id).requirement_ledger == live_before
                db.get(Project, project_id).requirement_ledger = []
                db.commit()
            _comparison_cache.clear()
            assert client.post(f"{versions_url}/compare", json={
                "base_version_id": baseline[0]["id"], "target_version_id": versions[0]["id"],
                "include_graph": True}).json() == data
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
