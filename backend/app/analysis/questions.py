import re

from app.schemas import ClarificationQuestion, ExtractedRequirement, RequirementCategory, RequirementStatus


def add_missing_decisions(text: str, requirements: list[ExtractedRequirement]) -> list[ExtractedRequirement]:
    """Record common unanswered decisions without inventing evidence or facts."""
    result = list(requirements)
    existing_categories = {item.category for item in result if item.status != RequirementStatus.MISSING}
    lower = text.casefold()
    def add(category: RequirementCategory, statement: str) -> None:
        result.append(ExtractedRequirement(
            id=f"r{len(result) + 1}", category=category, statement=statement,
            status=RequirementStatus.MISSING, confidence=1.0, evidence=[],
        ))

    if RequirementCategory.DEADLINE not in existing_categories:
        add(RequirementCategory.DEADLINE, "The delivery deadline has not been specified.")
    if not any(item.category in {RequirementCategory.DELIVERABLE, RequirementCategory.FEATURE} for item in result):
        add(RequirementCategory.DELIVERABLE, "The deliverable and scope have not been specified.")
    if any(term in lower for term in ("website", "web site", "app")) and not re.search(r"\b(?:provide|supply|write|content|copy|photos|images)\b", lower):
        add(RequirementCategory.RESPONSIBILITY, "Content ownership has not been specified.")
    if re.search(r"\b(?:website|web site)\b", lower) and not re.search(r"\b\d+\s+pages?\b", lower):
        add(RequirementCategory.DELIVERABLE, "The complete page list and page count are not specified.")
    if re.search(r"\b(?:website|web site|app)\b", lower) and not re.search(r"\b(?:customers?|users?|members?|staff|visitors?|clients?|students?|employees?|audience)\b", lower):
        add(RequirementCategory.OTHER, "The intended users are not specified.")
    if re.search(r"\b(?:online ordering|order online|online orders)\b", lower) and not re.search(r"\b(?:payment|pay|checkout|card|cash|invoice)\b", lower):
        add(RequirementCategory.FEATURE, "The ordering and payment flow is not specified.")
    if re.search(r"\b(?:booking|reservations?|reserve classes)\b", lower) and not re.search(r"\b(?:cancel|reschedul|change booking)\b", lower):
        add(RequirementCategory.CONSTRAINT, "Booking changes and cancellation rules are not specified.")
    has_budget = (
        re.search(r"\$\s?\d", lower)
        or re.search(r"\b(?:budget|cost|price|spend|invest)\b", lower)
        or re.search(r"\b\d[\d,]*\s?(?:usd|eur|gbp|cad|aud)\b", lower)
    )
    if any(term in lower for term in ("website", "web site", "app", "platform", "system", "product")) and not has_budget:
        add(RequirementCategory.CONSTRAINT, "The budget has not been specified.")
    if any(term in lower for term in ("website", "web site", "app", "platform", "system", "product")) and not re.search(
        r"\b(?:acceptance|accept(?:ed|able)?|sign\s?off|approval|done|launch criteria|success criteria|definition of done)\b",
        lower,
    ):
        add(RequirementCategory.OTHER, "Acceptance criteria for completion have not been specified.")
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
        elif "page list and page count" in item.statement:
            question = "Which pages are required, and how many pages should there be?"
            priority = 1
        elif item.category == RequirementCategory.DELIVERABLE:
            question = "What exactly should be delivered, and what is in scope?"
            priority = 1
        elif item.category == RequirementCategory.RESPONSIBILITY:
            question = "Who will provide the content and assets?"
            priority = 2
        elif "intended users" in item.statement:
            question = "Who are the intended users of this product?"
            priority = 2
        elif "ordering and payment flow" in item.statement:
            question = "How should online ordering and payment work?"
            priority = 1
        elif "Booking changes and cancellation" in item.statement:
            question = "Can customers cancel or reschedule bookings, and under what rules?"
            priority = 2
        elif "budget has not been specified" in item.statement:
            question = "What is the budget for this work?"
            priority = 1
        elif "Acceptance criteria" in item.statement:
            question = "What acceptance criteria will mark this work as complete?"
            priority = 2
        elif "meaning of" in item.statement.casefold():
            question = f"What do you mean by {item.evidence[0].quote!r}?"
            priority = 2
        else:
            question = f"Can you clarify: {item.statement.rstrip('.')}?"
            priority = 2
        requirement_ids = [item.id, *vague_time_ids] if item is deadline_missing else [item.id]
        questions.append(ClarificationQuestion(id=f"q{len(questions) + 1}", question=question, priority=priority, requirement_ids=requirement_ids))
    unique: dict[str, ClarificationQuestion] = {}
    for item in questions:
        key = item.question.casefold()
        if key in unique:
            unique[key].requirement_ids.extend(id for id in item.requirement_ids if id not in unique[key].requirement_ids)
        else:
            unique[key] = item
    return sorted(unique.values(), key=lambda item: item.priority)[:8]
