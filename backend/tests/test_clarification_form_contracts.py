import pytest
from pydantic import ValidationError

from app.clarification_forms import QuestionDefinition, QuestionType, validate_answer


def question(kind=QuestionType.SHORT_TEXT, **kwargs):
    return QuestionDefinition(question_text="Question", question_type=kind, display_order=1, **kwargs)


def test_choice_requires_unique_options():
    with pytest.raises(ValidationError):
        question(QuestionType.SINGLE_CHOICE, options=[{"id": "a", "label": "Same"}, {"id": "b", "label": "same"}])


def test_incompatible_options_are_rejected():
    with pytest.raises(ValidationError):
        question(QuestionType.BOOLEAN, options=[{"id": "yes", "label": "Yes"}])


def test_boolean_false_is_a_real_answer():
    assert validate_answer(question(QuestionType.BOOLEAN, required=True), False) is False


def test_numbers_reject_boolean_values():
    with pytest.raises(ValueError):
        validate_answer(question(QuestionType.NUMBER), True)


def test_date_is_normalized_to_iso_date():
    assert validate_answer(question(QuestionType.DATE), "2026-12-17") == "2026-12-17"
