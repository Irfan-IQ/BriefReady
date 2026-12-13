import asyncio
from datetime import date
from types import SimpleNamespace

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.models import BriefRequirement, GeminiBrief
from app.analysis.pipeline import analyze
from app.analysis.project_metadata import apply_candidates, candidates, resolve_input_type
from app.schemas import ClientInput


def run(text: str, deadline: str | None = None):
    output = GeminiBrief(brief_markdown="# Project brief", requirements=[
        BriefRequirement(id="deadline", category="deadline", statement=f"Deliver by {deadline}.",
                         status="confirmed", evidence_quotes=[deadline]),
    ] if deadline else [], questions=[])
    return asyncio.run(analyze(ClientInput(text=text), MockGeminiProvider(output)))


def project(**overrides):
    values = {"client_name": None, "project_type": "unknown", "deadline": None, "metadata_state": {}}
    values.update(overrides)
    return SimpleNamespace(**values)


def test_confident_metadata_uses_request_and_confirmed_deadline() -> None:
    response = run("We at Acme Technologies need an inventory management web application completed by March 15, 2027.", "March 15, 2027")
    item = project()
    apply_candidates(item, response, "run-one")
    assert item.client_name == "Acme Technologies"
    assert item.project_type == "software"
    assert item.deadline == date(2027, 3, 15)
    assert item.metadata_state["deadline"]["quote"] == "March 15, 2027"


def test_unrelated_date_and_company_mention_are_not_metadata() -> None:
    found = candidates(run("Acme Technologies sent a report on March 15, 2027. Build a dashboard."))
    assert "client_name" not in found
    assert "deadline" not in found
    assert "deadline" not in candidates(run("Review the proposal by March 15, 2027."))


def test_manual_clear_and_conflict_never_overwrite() -> None:
    response = run("We at Acme Technologies need a website by March 15, 2027.", "March 15, 2027")
    item = project(client_name=None, metadata_state={"client_name": {"locked": True}})
    apply_candidates(item, response, "run-one")
    assert item.client_name is None
    assert item.project_type == "software"
    later = run("We at Acme Technologies need a physical device by April 15, 2027.", "April 15, 2027")
    apply_candidates(item, later, "run-two")
    assert item.project_type == "software"
    assert item.deadline == date(2027, 3, 15)
    assert item.metadata_state["project_type"]["suggestion"]["value"] == "hardware"
    assert item.metadata_state["deadline"]["suggestion"]["value"] == "2027-04-15"


def test_unselected_analysis_type_is_resolved_from_explicit_request() -> None:
    assert resolve_input_type(ClientInput(text="Build a website")).project_type == "software"
    assert resolve_input_type(ClientInput(text="Build a sensor device")).project_type == "hardware"
    assert resolve_input_type(ClientInput(text="Build a website for a sensor device")).project_type == "unknown"
