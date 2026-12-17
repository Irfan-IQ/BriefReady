"""Focused regression tests for the final conversion hardening pass."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.converters.contracts import ConversionResult, SourceSegment, SourceType
from app.converters.errors import InvalidFileError
from app.converters.normalization import normalize_markdown_with_map
from app.converters.validation import validate_input


def test_normalization_preserves_indented_and_fenced_code() -> None:
    source = "    first()\r\n\r\n    second()\r\n```text\r\na\r\n\r\n\r\nb\r\n```\r\n"
    normalized, _ = normalize_markdown_with_map(source)
    assert normalized.startswith("    first()\n")
    assert "    second()\n" in normalized
    assert "a\n\n\nb" in normalized
    assert "\r" not in normalized


def test_conversion_result_rejects_segment_text_mismatch() -> None:
    with pytest.raises(ValueError, match="does not match"):
        ConversionResult(
            markdown="hello",
            detected_mime_type="text/plain",
            source_type=SourceType.TEXT,
            converter_name="test",
            character_count=5,
            conversion_duration_seconds=0,
            segments=[SourceSegment(text="world", start_offset=0, end_offset=5)],
        )


def test_invalid_source_type_hint_is_rejected() -> None:
    with pytest.raises(InvalidFileError, match="Source type hint"):
        validate_input(
            b"%PDF-1.7\n",
            filename="brief.pdf",
            source_type_hint=SourceType.TEXT,
            settings=Settings(),
        )
