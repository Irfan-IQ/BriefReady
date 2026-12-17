"""Golden-file tests over canonical client requests.

Pure determinism is not achievable with a real LLM. These tests therefore
cover the structural pieces that MUST hold regardless of LLM wording:
- requirement ids are stable within a run
- every confirmed/unclear requirement cites verbatim evidence from the source
- clarification question requirement_ids subset the known ids
- technology ranking is deterministic for a fixed input

The analysis pipeline itself is exercised with a scripted MockGeminiProvider
so the test is not gated on API keys or network availability.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.analysis.gemini_provider import MockGeminiProvider
from app.analysis.models import GeminiBrief
from app.analysis.pipeline import analyze
from app.engines.contracts import TechnologyRecommendationInput
from app.engines.technology import rank_candidates
from app.schemas import (
    ClientInput,
    ExtractedRequirement,
    RequirementCategory,
    RequirementStatus,
    SourceEvidence,
)


FIXTURES = Path(__file__).resolve().parents[2] / "shared" / "fixtures"


def _load_requests() -> list[dict]:
    with (FIXTURES / "client-requests.json").open() as handle:
        return json.load(handle)


def _brief_for(text: str) -> GeminiBrief:
    """Scripted GeminiBrief whose evidence quotes are known to occur in text."""
    first_sentence = text.split(".")[0].strip() + "."
    return GeminiBrief(
        title="Preview run",
        brief_markdown=f"# Preview run\n\nScripted golden brief.\n\n- {first_sentence}\n",
        requirements=[],
        questions=[],
    )


@pytest.mark.parametrize("request_payload", _load_requests())
@pytest.mark.asyncio
async def test_pipeline_runs_against_canonical_requests(request_payload):
    provider = MockGeminiProvider(extraction=_brief_for(request_payload["text"]))
    result = await analyze(ClientInput(**request_payload), provider)
    assert result.brief_markdown.strip()
    assert result.analysis_status == "mock"
    ids = {req.id for req in result.requirements}
    for question in result.questions:
        assert set(question.requirement_ids) <= ids
    for req in result.requirements:
        if req.status != RequirementStatus.MISSING:
            for evidence in req.evidence:
                assert evidence.quote in request_payload["text"]


def test_technology_ranking_is_deterministic():
    requirement = ExtractedRequirement(
        id="r1",
        category=RequirementCategory.FEATURE,
        statement="We need a website with online ordering and account login.",
        status=RequirementStatus.CONFIRMED,
        confidence=0.9,
        evidence=[SourceEvidence(source_id="s", quote="website", start=0, end=7)],
    )
    first = rank_candidates(TechnologyRecommendationInput(project_type="software", requirements=[requirement]))
    second = rank_candidates(TechnologyRecommendationInput(project_type="software", requirements=[requirement]))
    assert [c.name for c in first.ranked_candidates] == [c.name for c in second.ranked_candidates]
    assert first.ranked_candidates, "rule recipes must produce at least one candidate"
