"""Structured answer specification inference, validation, and fallback for clarification questions."""

from __future__ import annotations

import json
import re
from typing import Any

from app.clarification_forms import OptionDefinition, QuestionDefinition, QuestionType, ValidationConfig
from app.schemas import (
    ClarificationAnswerSpec,
    ClarificationOptionSpec,
    ClarificationQuestion,
    ClarificationValidationSpec,
    ExtractedRequirement,
    RequirementCategory,
)

_CURRENCY_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bINR\b|₹|\brupees?\b", "INR"),
    (r"\bUSD\b|\$|\bdollars?\b", "USD"),
    (r"\bEUR\b|€|\beuros?\b", "EUR"),
    (r"\bGBP\b|£|\bpounds?\b", "GBP"),
    (r"\bCAD\b", "CAD"),
    (r"\bAUD\b", "AUD"),
)

_LONG_TEXT_CUES = (
    "workflow",
    "flow",
    "rules",
    "under what",
    "acceptance criteria",
    "deliver",
    "scope",
    "visual",
    "design preference",
    "look and feel",
    "pages are required",
    "describe",
    "explain",
    "how should",
    "what do you mean",
)


def default_text_answer_spec(question_text: str) -> ClarificationAnswerSpec:
    lower = question_text.casefold()
    if any(cue in lower for cue in _LONG_TEXT_CUES) or len(question_text) > 120:
        return ClarificationAnswerSpec(question_type="long_text")
    return ClarificationAnswerSpec(question_type="short_text")


def validate_answer_spec(
    raw: ClarificationAnswerSpec | dict[str, Any] | None,
    question_text: str = "Clarification",
) -> ClarificationAnswerSpec:
    """Validate an answer_spec against QuestionDefinition rules, falling back to text on any error."""
    if raw is None:
        return default_text_answer_spec(question_text)
    try:
        spec = raw if isinstance(raw, ClarificationAnswerSpec) else ClarificationAnswerSpec.model_validate(raw)
        cfg_data = spec.validation_config.model_dump(exclude_none=True)
        qtype = QuestionType(spec.question_type)
        if qtype not in {QuestionType.SINGLE_CHOICE, QuestionType.MULTIPLE_CHOICE}:
            cfg_data.pop("allow_other", None)
            cfg_data.pop("allow_unsure", None)
            cfg_data.pop("min_selections", None)
            cfg_data.pop("max_selections", None)
        if qtype not in {QuestionType.SHORT_TEXT, QuestionType.LONG_TEXT}:
            cfg_data.pop("min_length", None)
            cfg_data.pop("max_length", None)
        if qtype != QuestionType.NUMBER:
            cfg_data.pop("minimum", None)
            cfg_data.pop("maximum", None)
            cfg_data.pop("unit", None)
        if qtype != QuestionType.DATE:
            cfg_data.pop("min_date", None)
            cfg_data.pop("max_date", None)
        options = [OptionDefinition(id=opt.id, label=opt.label) for opt in spec.options]
        validated = QuestionDefinition(
            question_text=question_text.strip() or "Clarification",
            question_type=qtype,
            display_order=1,
            options=options,
            validation_config=ValidationConfig.model_validate(cfg_data),
        )
        return ClarificationAnswerSpec(
            question_type=validated.question_type.value,
            options=[ClarificationOptionSpec(id=opt.id, label=opt.label) for opt in validated.options],
            validation_config=ClarificationValidationSpec.model_validate(
                validated.validation_config.model_dump()
            ),
        )
    except Exception:
        return default_text_answer_spec(question_text)


def _detect_currency(text: str) -> str | None:
    for pattern, code in _CURRENCY_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return code
    return None


def infer_deterministic_answer_spec(
    question: ClarificationQuestion,
    requirements: list[ExtractedRequirement] | None = None,
) -> ClarificationAnswerSpec:
    """Deterministically infer a safe, valid answer_spec from question and linked requirement metadata."""
    text = question.question.strip()
    lower = text.casefold()
    linked = [
        req for req in (requirements or [])
        if req.id in question.requirement_ids or (req.stable_id and req.stable_id in question.requirement_ids)
    ]
    categories = {req.category for req in linked}

    # 1. Exact delivery date -> date
    if (
        RequirementCategory.DEADLINE in categories
        or "exact delivery date" in lower
        or "delivery date" in lower
        or "launch date" in lower
        or "target date" in lower
        or (question.suggested_format and "YYYY-MM-DD" in question.suggested_format)
    ):
        return ClarificationAnswerSpec(question_type="date")

    # 2. Conflict questions between two explicit statements -> single_choice or long_text
    if question.ambiguity == "conflict":
        return ClarificationAnswerSpec(
            question_type="single_choice",
            options=[
                ClarificationOptionSpec(id="keep_existing", label="Keep the existing requirement"),
                ClarificationOptionSpec(id="adopt_new", label="Adopt the newer statement"),
            ],
            validation_config=ClarificationValidationSpec(allow_other=True, allow_unsure=True),
        )

    # 3. Open-ended workflow / rules / design / scope questions -> long_text
    if any(cue in lower for cue in _LONG_TEXT_CUES):
        return ClarificationAnswerSpec(question_type="long_text")

    # 4. Budget questions: number only when a specific currency is explicitly known and not asking for a range
    if "budget" in lower:
        currency = _detect_currency(text)
        if currency and "range" not in lower:
            return ClarificationAnswerSpec(
                question_type="number",
                validation_config=ClarificationValidationSpec(minimum=0, unit=currency),
            )
        return ClarificationAnswerSpec(question_type="short_text")

    # 5. Exact numeric quantity with an explicit unit (not asking for a list)
    qty_match = re.search(
        r"\bhow many\s+(pages|users|seats|items|products|screens|languages|locations|days|weeks|months)\b",
        lower,
    )
    if qty_match and "which " not in lower and "list" not in lower:
        return ClarificationAnswerSpec(
            question_type="number",
            validation_config=ClarificationValidationSpec(minimum=1, unit=qty_match.group(1)),
        )

    # 6. Clear yes/no decision without open-ended follow-up
    if re.match(r"^(?:is|are|should|do|does|will|can|would)\b", lower) and not re.search(
        r"\b(?:which|what|who|how|why|where|when|under what|rules|details|or)\b", lower
    ):
        return ClarificationAnswerSpec(question_type="boolean")

    # 7. Known authentication or payment method patterns -> choice
    if "authentication method" in lower or "sign-in method" in lower or "login method" in lower:
        return ClarificationAnswerSpec(
            question_type="single_choice",
            options=[
                ClarificationOptionSpec(id="email", label="Email and password"),
                ClarificationOptionSpec(id="google", label="Google sign-in"),
                ClarificationOptionSpec(id="both", label="Both"),
            ],
            validation_config=ClarificationValidationSpec(allow_other=True, allow_unsure=True),
        )
    if "payment method" in lower or "payment methods" in lower:
        return ClarificationAnswerSpec(
            question_type="multiple_choice",
            options=[
                ClarificationOptionSpec(id="cards", label="Credit/debit cards"),
                ClarificationOptionSpec(id="upi", label="UPI"),
                ClarificationOptionSpec(id="bank_transfer", label="Bank transfer"),
            ],
            validation_config=ClarificationValidationSpec(allow_other=True, allow_unsure=True),
        )

    # 8. Company / brand / contact / short factual questions -> short_text
    if any(cue in lower for cue in ("company name", "organization name", "project name", "who will provide", "intended users")):
        return ClarificationAnswerSpec(question_type="short_text")

    return default_text_answer_spec(text)


def ensure_question_answer_spec(
    question: ClarificationQuestion,
    requirements: list[ExtractedRequirement] | None = None,
) -> ClarificationQuestion:
    """Return a copy of question with a validated answer_spec."""
    if question.answer_spec is not None:
        spec = validate_answer_spec(question.answer_spec, question.question)
    else:
        spec = infer_deterministic_answer_spec(question, requirements)
    return question.model_copy(update={"answer_spec": spec})


async def enrich_project_questions_batch(
    questions: list[ClarificationQuestion],
    *,
    provider: Any | None = None,
    requirements: list[ExtractedRequirement] | None = None,
) -> list[ClarificationQuestion]:
    """Optional bounded single-batch enrichment for unresolved project questions.

    Never makes more than one provider call, preserves question IDs and requirement_ids,
    and falls back to deterministic answer specs when the provider is unavailable or mock.
    """
    baseline = [ensure_question_answer_spec(q, requirements) for q in questions]
    if not baseline or provider is None or not hasattr(provider, "suggest_answer_specs"):
        return baseline
    try:
        suggestions = await provider.suggest_answer_specs(baseline)
    except Exception:
        return baseline
    if not isinstance(suggestions, dict):
        return baseline
    enriched: list[ClarificationQuestion] = []
    for item in baseline:
        raw_spec = suggestions.get(item.id)
        if raw_spec is not None:
            validated = validate_answer_spec(raw_spec, item.question)
            enriched.append(item.model_copy(update={"answer_spec": validated}))
        else:
            enriched.append(item)
    return enriched
