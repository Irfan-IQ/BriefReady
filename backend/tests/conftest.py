"""Explicit model responses for integration tests; no extraction heuristics."""

import pytest

from app.analysis.models import BriefRequirement, GeminiBrief
from app.schemas import ClarificationQuestion


@pytest.fixture
def brief_response():
    def make(quote, *, statement="Build the requested website.", category="feature"):
        return GeminiBrief(
            title="Website Project", brief_markdown=f"# Website Project\n\n{statement}\n\n## Open decisions\nConfirm the project budget.\n",
            requirements=[
                BriefRequirement(id="r1", category=category, statement=statement,
                                 status="confirmed", evidence_quotes=[quote]),
                BriefRequirement(id="r2", category="constraint", statement="Project budget is unspecified.", status="missing"),
            ],
            questions=[ClarificationQuestion(id="q1", question="What is the project budget?", priority=1,
                                            requirement_ids=["r2"], blocking=True)],
        )
    return make
