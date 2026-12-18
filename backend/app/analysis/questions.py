import re
from dataclasses import dataclass

from app.analysis.question_specs import ensure_question_answer_spec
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
    if re.search(r"\b(?:online ordering|orders? online|online orders|place orders? online)\b", lower) and not re.search(r"\b(?:payment|pay|checkout|card|cash|invoice)\b", lower):
        add(RequirementCategory.FEATURE, "The ordering and payment flow is not specified.")
    if re.search(r"\b(?:booking|reservations?|reserve classes)\b", lower) and not re.search(r"\b(?:cancel|reschedul|change booking)\b", lower):
        add(RequirementCategory.CONSTRAINT, "Booking changes and cancellation rules are not specified.")
    has_budget = (
        re.search(r"\$\s?\d", lower)
        or re.search(r"\b(?:budget|spend|invest)\b|\b(?:project|development|total)\s+(?:cost|price)\b", lower)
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


@dataclass(frozen=True)
class _Template:
    question: str
    priority: int
    reason: str
    blocking: bool
    suggested_format: str | None


def _template_for(item: ExtractedRequirement, conflict_questions: dict[str, str]) -> _Template:
    statement = item.statement
    if statement.startswith("Conflicting statements about "):
        topic = statement.removeprefix("Conflicting statements about ").removesuffix(".")
        return _Template(
            question=conflict_questions.get(topic, f"Which instruction about {topic} should we follow?"),
            priority=1,
            reason=f"The client gave conflicting statements about {topic}; both cannot hold.",
            blocking=True,
            suggested_format="One of the two quoted statements, or a replacement value.",
        )
    if item.category == RequirementCategory.DEADLINE:
        return _Template(
            "What is the exact delivery date, including the year?", 1,
            "No explicit deadline or year was given in the request.", True,
            "A date in YYYY-MM-DD form (for example 2027-03-15).",
        )
    if "page list and page count" in statement:
        return _Template(
            "Which pages are required, and how many pages should there be?", 1,
            "Website pages affect scope, timeline, and cost estimates.", True,
            "A list of page titles and a total count.",
        )
    if item.category == RequirementCategory.DELIVERABLE:
        return _Template(
            "What exactly should be delivered, and what is in scope?", 1,
            "No deliverable or scope boundary was stated in the request.", True,
            "A short list of concrete deliverables and anything explicitly out of scope.",
        )
    if item.category == RequirementCategory.RESPONSIBILITY:
        return _Template(
            "Who will provide the content and assets?", 2,
            "Content ownership was not stated; it affects timeline and dependencies.", False,
            "Name the party responsible for copy, images, and other assets.",
        )
    if "intended users" in statement:
        return _Template(
            "Who are the intended users of this product?", 2,
            "The intended audience was not stated in the request.", False,
            "A short description of the target audience (role, size, context).",
        )
    if "ordering and payment flow" in statement:
        return _Template(
            "How should online ordering and payment work?", 1,
            "Online ordering was mentioned, but payment handling was not specified.", True,
            "The payment providers, flow steps, and any card or invoice rules.",
        )
    if "Booking changes and cancellation" in statement:
        return _Template(
            "Can customers cancel or reschedule bookings, and under what rules?", 2,
            "Booking features were mentioned, but cancellation rules were not stated.", False,
            "The cancellation window, fees, and who may reschedule.",
        )
    if "budget has not been specified" in statement:
        return _Template(
            "What is the budget for this work?", 1,
            "No budget or price range was mentioned in the request.", True,
            "A single figure or a range in a stated currency (for example USD 10,000).",
        )
    if "Acceptance criteria" in statement:
        return _Template(
            "What acceptance criteria will mark this work as complete?", 2,
            "No definition of done or acceptance criteria were stated.", False,
            "A short checklist of measurable conditions that must hold at delivery.",
        )
    if "meaning of" in statement.casefold():
        quote = item.evidence[0].quote if item.evidence else statement
        return _Template(
            f"What do you mean by {quote!r}?", 2,
            f"The wording {quote!r} is vague or ambiguous in this context.", False,
            "A concrete definition or example in your own words.",
        )
    return _Template(
        f"Can you clarify: {statement.rstrip('.')}?", 2,
        "This requirement could not be confirmed from the original text alone.", False,
        None,
    )


def generate_questions(requirements: list[ExtractedRequirement], conflict_questions: dict[str, str] | None = None) -> list[ClarificationQuestion]:
    """Build clarification questions from Unclear and Missing requirements only."""
    conflict_questions = conflict_questions or {}
    questions: list[ClarificationQuestion] = []
    deadline_missing = next((item for item in requirements if item.category == RequirementCategory.DEADLINE and item.status == RequirementStatus.MISSING), None)
    vague_time_ids = [item.id for item in requirements if item.status == RequirementStatus.UNCLEAR and item.evidence and item.evidence[0].quote.casefold() in {"asap", "soon", "quickly"}]
    for item in requirements:
        if item.status == RequirementStatus.CONFIRMED:
            continue
        if deadline_missing and item.id in vague_time_ids:
            continue
        template = _template_for(item, conflict_questions)
        if item.statement.startswith("Conflicting statements about "):
            ambiguity = "conflict"
        elif item.status == RequirementStatus.MISSING:
            ambiguity = "missing"
        else:
            ambiguity = "unclear"
        requirement_ids = [item.id, *vague_time_ids] if item is deadline_missing else [item.id]
        q = ClarificationQuestion(
            id=f"q{len(questions) + 1}",
            question=template.question,
            priority=template.priority,
            requirement_ids=requirement_ids,
            reason=template.reason,
            ambiguity=ambiguity,
            blocking=template.blocking,
            suggested_format=template.suggested_format,
        )
        questions.append(ensure_question_answer_spec(q, requirements))
    unique: dict[str, ClarificationQuestion] = {}
    for item in questions:
        key = item.question.casefold()
        if key in unique:
            merged = unique[key]
            merged.requirement_ids.extend(id for id in item.requirement_ids if id not in merged.requirement_ids)
            merged.blocking = merged.blocking or item.blocking
        else:
            unique[key] = item
    return sorted(unique.values(), key=lambda item: (item.priority, 0 if item.blocking else 1))[:8]


def build_clarification_message(questions: list[ClarificationQuestion]) -> str:
    """A copy-ready message a project manager can send to the client.

    No email transport is implemented; only text generation.
    """
    if not questions:
        return "No clarification questions. The brief covers everything that was asked."
    lines = [
        "Hi,",
        "",
        "To finalise the brief we need a few clarifications. Where possible, "
        "please reply in the suggested format next to each question.",
        "",
    ]
    for index, question in enumerate(questions, 1):
        tag = " (blocks implementation)" if question.blocking else ""
        lines.append(f"{index}. {question.question}{tag}")
        if question.reason:
            lines.append(f"   Why we ask: {question.reason}")
        if question.suggested_format:
            lines.append(f"   Suggested format: {question.suggested_format}")
    lines.extend(["", "Thanks."])
    return "\n".join(lines) + "\n"
