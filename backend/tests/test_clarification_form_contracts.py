import pytest
from pydantic import ValidationError

from app.clarification_forms import QuestionDefinition, QuestionType, validate_answer
from app.models import ClarificationFormQuestion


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


def test_persisted_json_options_validate_without_attribute_error():
    persisted = ClarificationFormQuestion(
        question_text="Pick one", question_type="single_choice", display_order=1,
        required=True, options=[{"id": "a", "label": "A"}], validation_config={}, source_metadata={}
    )
    assert validate_answer(persisted, "a") == {"selected": ["a"]}


def test_single_choice_rejects_multiple_options():
    q = question(QuestionType.SINGLE_CHOICE, options=[{"id": "a", "label": "A"}, {"id": "b", "label": "B"}])
    with pytest.raises(ValueError):
        validate_answer(q, {"selected": ["a", "b"]})


def test_other_and_unsure_are_exclusive_and_bounded():
    q = question(QuestionType.MULTIPLE_CHOICE, options=[{"id": "a", "label": "A"}], validation_config={"allow_other": True, "allow_unsure": True})
    assert validate_answer(q, {"selected": ["__other__"], "other_text": "Custom"})["other_text"] == "Custom"
    with pytest.raises(ValueError):
        validate_answer(q, {"selected": ["__unsure__", "a"]})


def test_text_has_safe_default_limit():
    with pytest.raises(ValueError):
        validate_answer(question(QuestionType.SHORT_TEXT), "x" * 501)
