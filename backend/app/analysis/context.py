"""Shared project context merging.

The goal is to carry previously confirmed decisions, unresolved questions, and
the latest brief across multiple conversations in one project without sending
the full project history to Gemini on every request. A new message is analysed
on its own (so evidence spans stay valid), and we merge the result with the
project's prior state.
"""

from dataclasses import dataclass

from app.schemas import (
    AnalysisResponse, ClarificationQuestion, ExtractedRequirement,
    RequirementStatus,
)


@dataclass(frozen=True)
class ProjectKnowledge:
    """Bounded snapshot of what is already settled in a project."""

    confirmed_requirements: list[ExtractedRequirement]
    unresolved_requirements: list[ExtractedRequirement]
    open_questions: list[ClarificationQuestion]
    latest_brief_markdown: str
    shared_context: str


def _topic_key(req: ExtractedRequirement) -> str:
    """Rough topic key for cross-run identity: statement casefold stripped of trailing punctuation."""
    return req.statement.casefold().strip().rstrip(".")


def build_knowledge(previous_responses: list[AnalysisResponse], shared_context: str, latest_brief_markdown: str) -> ProjectKnowledge:
    """Aggregate previously confirmed and unresolved requirements across runs.

    The most recent occurrence of a requirement wins so a later clarification
    supersedes an earlier one.
    """
    by_key_confirmed: dict[str, ExtractedRequirement] = {}
    by_key_unresolved: dict[str, ExtractedRequirement] = {}
    seen_question_keys: set[str] = set()
    questions: list[ClarificationQuestion] = []
    for response in previous_responses:
        for req in response.requirements:
            key = _topic_key(req)
            if not key:
                continue
            if req.status == RequirementStatus.CONFIRMED:
                by_key_confirmed[key] = req
                by_key_unresolved.pop(key, None)
            else:
                if key not in by_key_confirmed:
                    by_key_unresolved[key] = req
        for question in response.questions:
            key = question.question.casefold().strip()
            if key in seen_question_keys:
                continue
            seen_question_keys.add(key)
            questions.append(question)
    return ProjectKnowledge(
        confirmed_requirements=list(by_key_confirmed.values()),
        unresolved_requirements=list(by_key_unresolved.values()),
        open_questions=questions,
        latest_brief_markdown=latest_brief_markdown,
        shared_context=shared_context,
    )


def _without_evidence(req: ExtractedRequirement, new_id: str) -> ExtractedRequirement:
    """Preserve a prior requirement into a new run without claiming evidence in the new text.

    The carried entry has no evidence span in this new message, so it is stored
    as Missing (needs reconfirmation). The statement notes the carry-over so the
    frontend can style it differently without inventing client text.
    """
    return req.model_copy(update={
        "id": new_id,
        "evidence": [],
        "status": RequirementStatus.MISSING,
        "statement": f"Previously confirmed: {req.statement.rstrip('.')}. Please reconfirm.",
    })


def merge_with_knowledge(
    new_response: AnalysisResponse, knowledge: ProjectKnowledge,
) -> AnalysisResponse:
    """Merge the new analysis response with the project's prior knowledge.

    - Previously confirmed requirements that the new message does not touch are
      kept as Unclear carry-overs (no evidence in the new text, so they cannot be
      Confirmed; a dedicated endpoint can reconfirm them explicitly).
    - If a new requirement conflicts with a prior Confirmed one, both entries
      remain visible and a conflict warning is appended.
    - The new message's own confirmations win.
    """
    new_keys = {_topic_key(req) for req in new_response.requirements if _topic_key(req)}
    carried: list[ExtractedRequirement] = []
    conflict_notes: list[str] = []
    for prior in knowledge.confirmed_requirements:
        key = _topic_key(prior)
        if key in new_keys:
            matching_new = next(
                req for req in new_response.requirements if _topic_key(req) == key
            )
            if (
                matching_new.status == RequirementStatus.CONFIRMED
                and matching_new.statement.casefold() != prior.statement.casefold()
            ):
                conflict_notes.append(
                    f"The new message changes a previously confirmed decision: {prior.statement!r} → {matching_new.statement!r}."
                )
            continue
        new_id = f"carry-{len(carried) + 1}"
        carried.append(_without_evidence(prior, new_id))

    merged_requirements = list(new_response.requirements) + carried
    merged_warnings = list(new_response.warnings)
    if carried:
        merged_warnings.append(f"Carried {len(carried)} requirement(s) from earlier conversations; please reconfirm.")
    if conflict_notes:
        merged_warnings.extend(conflict_notes)
    return new_response.model_copy(update={
        "requirements": merged_requirements,
        "warnings": merged_warnings,
        "analysis_status": "degraded" if merged_warnings else new_response.analysis_status,
    })
