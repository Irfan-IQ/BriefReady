"""Shared project context for LLM-authored briefs.

The goal is to carry previously confirmed decisions, unresolved questions, and
the latest brief across multiple conversations in one project without sending
the full project history to Gemini on every request. Prior state is passed to
the LLM as background before it writes the final response. Code does not merge
or reclassify its output afterward.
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
    shared_context_reviewed: bool = True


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


def build_knowledge_from_ledger(snapshot: list[dict], shared_context: str,
                                latest_brief_markdown: str, reviewed: bool = True) -> ProjectKnowledge:
    from app.analysis.project_ledger import ProjectRequirementRecord
    from app.analysis.questions import generate_questions

    records = [ProjectRequirementRecord.model_validate(item) for item in snapshot]
    confirmed = [item.requirement for item in records if item.lifecycle == "active" and
                 item.requirement.status == RequirementStatus.CONFIRMED]
    unresolved = [item.requirement for item in records if item.lifecycle == "review"]
    return ProjectKnowledge(confirmed_requirements=confirmed, unresolved_requirements=unresolved,
                            open_questions=generate_questions(unresolved),
                            latest_brief_markdown=latest_brief_markdown,
                            shared_context=shared_context, shared_context_reviewed=reviewed)


_MAX_CONFIRMED = 30
_MAX_UNRESOLVED = 20
_MAX_QUESTIONS = 12
_MAX_SHARED_CHARS = 4000
_MAX_CONTEXT_CHARS = 12000


def knowledge_context(knowledge: ProjectKnowledge) -> str:
    """Send prior decisions to the LLM; never merge rules into its final response.

    Bounded: keeps the most recent N confirmed/unresolved requirements and
    questions, and truncates the brief Markdown to a fixed character budget so
    long-lived projects do not blow past model input limits.
    """
    import json

    confirmed = knowledge.confirmed_requirements[-_MAX_CONFIRMED:]
    unresolved = knowledge.unresolved_requirements[-_MAX_UNRESOLVED:]
    questions = knowledge.open_questions[-_MAX_QUESTIONS:]
    # The previous generated brief is prose, not verified client evidence.
    # Keep explicit, provenance-aware records instead of sending it again.
    truncated = bool(knowledge.latest_brief_markdown)
    # Unreviewed shared_context is withheld. A previously injected model can
    # otherwise poison every subsequent analysis run on this project.
    shared = knowledge.shared_context[:_MAX_SHARED_CHARS] if knowledge.shared_context_reviewed else ""
    truncated = truncated or len(knowledge.shared_context) > len(shared)
    def compact(item: ExtractedRequirement) -> dict:
        return {"statement": item.statement, "status": item.status,
                "modality": item.modality, "polarity": item.polarity,
                "evidence": [{"source_id": e.source_id, "quote": e.quote[:200]} for e in item.evidence[:2]]}
    payload = {
        "shared_context": shared,
        "shared_context_withheld": not knowledge.shared_context_reviewed and bool(knowledge.shared_context),
        "confirmed_requirements": [compact(item) for item in confirmed],
        "unresolved_requirements": [compact(item) for item in unresolved],
        "open_questions": [{"question": item.question, "reason": item.reason} for item in questions],
        "historical_brief_withheld": bool(knowledge.latest_brief_markdown),
        "context_truncated": truncated or (
            len(knowledge.confirmed_requirements) > _MAX_CONFIRMED
            or len(knowledge.unresolved_requirements) > _MAX_UNRESOLVED
            or len(knowledge.open_questions) > _MAX_QUESTIONS
        ),
    }
    while len(json.dumps(payload)) > _MAX_CONTEXT_CHARS:
        payload["context_truncated"] = True
        if payload["confirmed_requirements"]:
            payload["confirmed_requirements"].pop(0)
        elif payload["unresolved_requirements"]:
            payload["unresolved_requirements"].pop(0)
        elif payload["open_questions"]:
            payload["open_questions"].pop(0)
        else:
            payload["shared_context"] = payload["shared_context"][:max(0, len(payload["shared_context"]) - 500)]
    return json.dumps(payload)
