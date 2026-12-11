import re

from app.schemas import ClarificationQuestion, ExtractedRequirement, RequirementCategory, RequirementStatus


def add_missing_decisions(text: str, requirements: list[ExtractedRequirement]) -> list[ExtractedRequirement]:
    """Record common unanswered decisions without inventing evidence or facts."""
    result = list(requirements)
    existing_categories = {item.category for item in result if item.status != RequirementStatus.MISSING}
    lower = text.casefold()
    if RequirementCategory.DEADLINE not in existing_categories:
        result.append(ExtractedRequirement(
            id=f"r{len(result) + 1}", category=RequirementCategory.DEADLINE,
            statement="The delivery deadline has not been specified.", status=RequirementStatus.MISSING,
            confidence=1.0, evidence=[],
        ))
    if not any(item.category in {RequirementCategory.DELIVERABLE, RequirementCategory.FEATURE} for item in result):
        result.append(ExtractedRequirement(
            id=f"r{len(result) + 1}", category=RequirementCategory.DELIVERABLE,
            statement="The deliverable and scope have not been specified.", status=RequirementStatus.MISSING,
            confidence=1.0, evidence=[],
        ))
    if any(term in lower for term in ("website", "web site", "app")) and not re.search(r"\b(?:provide|supply|write|content|copy|photos|images)\b", lower):
        result.append(ExtractedRequirement(
            id=f"r{len(result) + 1}", category=RequirementCategory.RESPONSIBILITY,
            statement="Content ownership has not been specified.", status=RequirementStatus.MISSING,
            confidence=1.0, evidence=[],
        ))
    return result


def generate_questions(requirements: list[ExtractedRequirement], conflict_questions: dict[str, str] | None = None) -> list[ClarificationQuestion]:
    conflict_questions = conflict_questions or {}
    questions: list[ClarificationQuestion] = []
    deadline_missing = next((item for item in requirements if item.category == RequirementCategory.DEADLINE and item.status == RequirementStatus.MISSING), None)
    vague_time_ids = [item.id for item in requirements if item.status == RequirementStatus.UNCLEAR and item.evidence and item.evidence[0].quote.casefold() in {"asap", "soon", "quickly"}]
    for item in requirements:
        if item.status == RequirementStatus.CONFIRMED:
            continue
        if deadline_missing and item.id in vague_time_ids:
            continue
        topic = item.statement.removeprefix("Conflicting statements about ").removesuffix(".")
        if item.statement.startswith("Conflicting statements about "):
            question = conflict_questions.get(topic, f"Which instruction about {topic} should we follow?")
            priority = 1
        elif item.category == RequirementCategory.DEADLINE:
            question = "What is the exact delivery date, including the year?"
            priority = 1
        elif item.category == RequirementCategory.DELIVERABLE:
            question = "What exactly should be delivered, and what is in scope?"
            priority = 1
        elif item.category == RequirementCategory.RESPONSIBILITY:
            question = "Who will provide the content and assets?"
            priority = 2
        elif "meaning of" in item.statement.casefold():
            question = f"What do you mean by {item.evidence[0].quote!r}?"
            priority = 2
        else:
            question = f"Can you clarify: {item.statement.rstrip('.')}?"
            priority = 2
        requirement_ids = [item.id, *vague_time_ids] if item is deadline_missing else [item.id]
        questions.append(ClarificationQuestion(id=f"q{len(questions) + 1}", question=question, priority=priority, requirement_ids=requirement_ids))
    return sorted(questions, key=lambda item: item.priority)
