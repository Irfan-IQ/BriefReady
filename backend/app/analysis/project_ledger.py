"""Incremental project snapshot with conservative semantic change adjudication.

Historical analysis JSON stays immutable. Each accepted update changes one record;
unrelated records are copied through unchanged. Ambiguous changes enter review.
"""

from __future__ import annotations

import re
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from app.analysis.identity import _key, _topic
from app.analysis.scope import accepted
from app.analysis.semantic_models import EmbeddingModel, NLIModel, cosine
from app.schemas import AnalysisResponse, ExtractedRequirement
from app.schemas import RequirementStatus


class ProjectRequirementRecord(BaseModel):
    stable_id: str
    requirement: ExtractedRequirement
    lifecycle: Literal["active", "review", "superseded", "rejected"] = "review"
    review_reason: str = ""
    superseded_by: str | None = None
    conflicts_with: list[str] = Field(default_factory=list)
    history: list[dict] = Field(default_factory=list)


def _numbers(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"(?<![\w])\d+(?:[,.]\d+)*", text))


def _explicit_change(text: str) -> bool:
    return bool(re.search(r"\b(?:remove|replace|instead|change|cancel|drop|no longer|now require)\b", text, re.I))


def _event(req: ExtractedRequirement, analysis_id: str, change: str) -> dict:
    return {"analysis_id": analysis_id, "requirement_id": req.id,
            "statement": req.statement, "status": req.status.value,
            "evidence": [item.model_dump(mode="json") for item in req.evidence], "change": change}


async def _semantic_relation(old: ExtractedRequirement, new: ExtractedRequirement,
                             embedder: EmbeddingModel | None, nli: NLIModel | None,
                             deadline: float) -> str:
    if embedder is None or nli is None:
        return "unavailable"
    try:
        vectors = await embedder.embed([old.statement, new.statement], deadline)
        if vectors.shape[0] != 2 or cosine(np.asarray(vectors[0]), np.asarray(vectors[1:]))[0] < 0.68:
            return "unrelated"
        forward, backward = await nli.predict([(old.statement, new.statement),
                                               (new.statement, old.statement)], deadline)
        if min(forward.get("entailment", 0), backward.get("entailment", 0)) >= 0.72:
            return "equivalent"
        if max(forward.get("contradiction", 0), backward.get("contradiction", 0)) >= 0.70:
            return "contradiction"
        if max(forward.get("entailment", 0), backward.get("entailment", 0)) >= 0.72:
            return "clarification"
    except Exception:
        return "unavailable"
    return "uncertain"


async def update_project_ledger(existing: list[dict], response: AnalysisResponse,
                                embedder: EmbeddingModel | None = None,
                                nli: NLIModel | None = None,
                                deadline: float = 4.0) -> tuple[list[dict], list[str], dict[str, str]]:
    records = [ProjectRequirementRecord.model_validate(item) for item in existing]
    by_id = {item.stable_id: item for item in records}
    warnings: list[str] = []
    remap: dict[str, str] = {}
    for req in response.requirements:
        stable = req.stable_id
        if not stable:
            raise ValueError("Project reconciliation requires a stable requirement ID")
        exact = by_id.get(stable) or next((item for item in records if item.lifecycle == "active" and
                                            _key(item.requirement) == _key(req)), None)
        if exact:
            req = req.model_copy(update={"stable_id": exact.stable_id})
            # A repeated mention can clarify status, but an unsupported re-extraction
            # never removes an earlier accepted commitment.
            change = "clarified" if exact.requirement.status != req.status else "unchanged"
            exact.history.append(_event(req, response.analysis_id, change))
            if accepted(req):
                exact.requirement = req
                exact.lifecycle = "active"
                exact.review_reason = ""
            remap[req.id] = exact.stable_id
            continue
        candidates = [item for item in records if item.lifecycle == "active" and
                      item.requirement.category == req.category and _topic(item.requirement) and _topic(req) and
                      len(_topic(item.requirement) & _topic(req)) /
                      len(_topic(item.requirement) | _topic(req)) >= 0.5]
        candidate = max(candidates, key=lambda item: len(_topic(item.requirement) & _topic(req)), default=None)
        relation = (await _semantic_relation(candidate.requirement, req, embedder, nli, deadline)
                    if candidate else "unrelated")
        facts_differ = bool(candidate and _numbers(candidate.requirement.statement) != _numbers(req.statement))
        same_structure = bool(candidate and candidate.requirement.polarity == req.polarity and
                              candidate.requirement.modality == req.modality)
        if candidate and accepted(req) and same_structure and not facts_differ and relation in {"equivalent", "clarification"}:
            req = req.model_copy(update={"stable_id": candidate.stable_id,
                                          "change_type": "unchanged" if relation == "equivalent" else "clarified"})
            candidate.history.append(_event(req, response.analysis_id, req.change_type))
            candidate.requirement = req
            remap[req.id] = candidate.stable_id
            continue
        if candidate and accepted(req) and _explicit_change(response.input.text) and relation == "contradiction":
            candidate.lifecycle = "superseded"
            candidate.superseded_by = stable
            candidate.history.append(_event(req, response.analysis_id, "superseded"))
            record = ProjectRequirementRecord(stable_id=stable, requirement=req, lifecycle="active",
                                              history=[_event(req, response.analysis_id, "modified")])
        elif candidate:
            record = ProjectRequirementRecord(stable_id=stable, requirement=req, lifecycle="review",
                                              review_reason="Potential scope change; confirm against earlier client evidence.",
                                              conflicts_with=[candidate.stable_id],
                                              history=[_event(req, response.analysis_id, "review")])
            warnings.append(f"Requirement {req.id} may change earlier project scope and needs review.")
        else:
            record = ProjectRequirementRecord(stable_id=stable, requirement=req,
                                              lifecycle="active" if accepted(req) else "review",
                                              review_reason="Not an accepted commitment" if not accepted(req) else "",
                                              history=[_event(req, response.analysis_id, "new")])
        records.append(record)
        by_id[stable] = record
        remap[req.id] = stable
    return [item.model_dump(mode="json") for item in records], warnings, remap


def resolve_project_requirement(existing: list[dict], stable_id: str, decision: Literal["accept", "reject"],
                                expected_history_length: int, reviewer_id: str) -> list[dict]:
    """Apply an explicit owner decision with optimistic concurrency protection."""
    records = [ProjectRequirementRecord.model_validate(item) for item in existing]
    target = next((item for item in records if item.stable_id == stable_id), None)
    if target is None:
        raise KeyError(stable_id)
    if target.lifecycle != "review" or len(target.history) != expected_history_length:
        raise ValueError("Requirement review has changed; reload the project ledger")
    if decision == "accept" and not accepted(target.requirement):
        raise ValueError("A requirement without verified client evidence needs new evidence before acceptance")
    target.lifecycle = "active" if decision == "accept" else "rejected"
    target.review_reason = ""
    target.history.append({"change": f"owner_{decision}", "reviewer_id": reviewer_id})
    if decision == "accept":
        for item in records:
            if item.stable_id in target.conflicts_with and item.lifecycle == "active":
                item.lifecycle = "superseded"
                item.superseded_by = target.stable_id
                item.history.append({"change": "superseded_by_owner_review", "reviewer_id": reviewer_id})
    return [item.model_dump(mode="json") for item in records]


def render_project_brief(title: str, records: list[ProjectRequirementRecord]) -> str:
    """Render accepted project scope and review items from the persisted ledger."""
    lines = [f"# {title or 'Project brief'}"]
    groups = (
        ("Confirmed scope", lambda r: r.lifecycle == "active" and accepted(r.requirement) and
         r.requirement.polarity != "negative" and r.requirement.modality not in {"preferred", "optional", "conditional"}),
        ("Explicit exclusions", lambda r: r.lifecycle == "active" and accepted(r.requirement) and
         (r.requirement.polarity == "negative" or r.requirement.modality == "prohibited")),
        ("Conditional scope", lambda r: r.lifecycle == "active" and accepted(r.requirement) and
         r.requirement.modality == "conditional"),
        ("Preferences", lambda r: r.lifecycle == "active" and accepted(r.requirement) and
         r.requirement.modality == "preferred"),
        ("Needs review", lambda r: r.lifecycle == "review"),
    )
    for heading, predicate in groups:
        selected = [record for record in records if predicate(record)]
        if selected:
            lines.extend(["", f"## {heading}", ""])
            lines.extend(f"- {record.requirement.statement}" for record in selected)
    return "\n".join(lines).rstrip() + "\n"


def project_outputs(project_id: str, title: str, project_type: str, snapshot: list[dict]) -> dict:
    """Recompute cheap deterministic outputs from the canonical snapshot on read."""
    from app.analysis.question_specs import ensure_question_answer_spec
    from app.analysis.questions import generate_questions
    from app.engines.action_brief import generate_action_brief
    from app.engines.clarifications import rank_clarifications
    from app.engines.contracts import ActionBriefInput, ClarificationRankingInput, TechnologyRecommendationInput
    from app.engines.technology import rank_candidates
    from app.schemas import ClarificationQuestion

    records = [ProjectRequirementRecord.model_validate(item) for item in snapshot]
    requirements = []
    for record in records:
        if record.lifecycle in {"superseded", "rejected"}:
            continue
        review_status = (RequirementStatus.UNCLEAR if record.lifecycle == "review" and
                         record.requirement.status == RequirementStatus.CONFIRMED else record.requirement.status)
        req = record.requirement.model_copy(update={"id": record.stable_id, "stable_id": record.stable_id,
                                            "status": review_status})
        requirements.append(req)
    special_review_ids = {record.stable_id for record in records if record.lifecycle == "review" and
                          "scope change" in record.review_reason.casefold()}
    questions = generate_questions([item for item in requirements if item.status != RequirementStatus.CONFIRMED
                                    and item.id not in special_review_ids])
    covered = {rid for question in questions for rid in question.requirement_ids}
    for record in records:
        if record.lifecycle != "review" or record.stable_id in covered:
            continue
        questions.append(ensure_question_answer_spec(ClarificationQuestion(
            id=f"project-review-{record.stable_id}",
            question=f"Please confirm whether this changes the agreed scope: {record.requirement.statement.rstrip('.')}?",
            priority=1, requirement_ids=[record.stable_id], reason=record.review_reason,
            ambiguity="conflict", blocking=True), requirements))
    ranked = rank_clarifications(ClarificationRankingInput(questions=questions, requirements=requirements))
    by_question = {question.id: question for question in questions}
    questions = [by_question[item.question_id] for item in ranked.ranked]
    tasks = generate_action_brief(ActionBriefInput(requirements=requirements, questions=questions)).ordered_tasks
    stacks = (rank_candidates(TechnologyRecommendationInput(project_type="software", requirements=requirements))
              .ranked_candidates if project_type == "software" else [])
    return {"project_id": project_id, "records": [item.model_dump(mode="json") for item in records],
            "requirements": [item.model_dump(mode="json") for item in requirements],
            "questions": [item.model_dump(mode="json") for item in questions],
            "tasks": [item.model_dump(mode="json") for item in tasks],
            "stack_candidates": [item.model_dump(mode="json") for item in stacks],
            "brief_markdown": render_project_brief(title, records)}
