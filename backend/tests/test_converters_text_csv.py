"""Unit tests for Phase 2: faithful text, Markdown, and CSV conversion."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.converters import (
    ConversionService,
    EmptyInputError,
    InvalidFileError,
    SourceType,
    create_default_registry,
)


def _make_service() -> ConversionService:
    return ConversionService(registry=create_default_registry(), settings=Settings())


def _assert_valid_segments(result) -> None:
    assert len(result.segments) >= 1
    for seg in result.segments:
        assert 0 <= seg.start_offset < seg.end_offset <= len(result.markdown)
        assert result.markdown[seg.start_offset : seg.end_offset] == seg.text


def test_direct_pasted_text_and_txt_preserve_negations_deadlines_and_amounts():
    service = _make_service()
    text = (
        "Must NOT exceed $45,000.00.\n"
        "We cannot launch before 2026-12-31, and never share €12,500 reserve."
    )

    pasted = service.convert_bytes(text.encode("utf-8"), source_type_hint=SourceType.TEXT)
    assert pasted.converter_name == "text"
    assert pasted.detected_mime_type == "text/plain"
    assert pasted.original_filename is None
    assert pasted.markdown == text
    assert pasted.character_count == len(text)
    _assert_valid_segments(pasted)

    from_file = service.convert_bytes(text.encode("utf-8"), filename="notes.txt")
    assert from_file.converter_name == "text"
    assert from_file.original_filename == "notes.txt"
    assert from_file.markdown == text
    _assert_valid_segments(from_file)


def test_utf8_bom_and_utf16_decoding():
    service = _make_service()
    sample = "Budget cap: $12,500 by 2026-11-30."

    # UTF-8 with BOM
    utf8_bom = sample.encode("utf-8-sig")
    res_utf8_bom = service.convert_bytes(utf8_bom, filename="bom.txt")
    assert res_utf8_bom.markdown == sample
    assert not res_utf8_bom.markdown.startswith("\ufeff")

    # UTF-16 with BOM (LE and BE)
    res_utf16_le = service.convert_bytes(
        b"\xff\xfe" + sample.encode("utf-16-le"),
        filename="le.txt",
    )
    assert res_utf16_le.markdown == sample

    res_utf16_be = service.convert_bytes(
        b"\xfe\xff" + sample.encode("utf-16-be"),
        filename="be.txt",
    )
    assert res_utf16_be.markdown == sample

    # BOM-less UTF-16 LE
    res_bomless = service.convert_bytes(sample.encode("utf-16-le"), filename="bomless.txt")
    assert res_bomless.markdown == sample


def test_charset_normalizer_fallback_and_undecodable_rejection():
    service = _make_service()
    # Longer Windows-1252 / Latin-1 string so charset-normalizer has sufficient context.
    latin_text = (
        "The client budget is 12,500 EUR at Café Résumé, and the deadline is 2026-12-31.\n"
        "Please ensure all deliverables are reviewed before the final sign-off.\n"
    )
    encoded = latin_text.encode("cp1252")
    result = service.convert_bytes(encoded, filename="legacy.txt")
    assert "12,500 EUR" in result.markdown
    assert "2026-12-31" in result.markdown
    assert "\ufffd" not in result.markdown
    assert any(w.code == "fallback_encoding" for w in result.warnings)

    # Undecodable / random high-byte binary payload must not silently replace characters.
    undecodable = bytes(range(128, 256))
    with pytest.raises(InvalidFileError):
        service.convert_bytes(undecodable, filename="corrupt.txt")


def test_unicode_and_multilingual_content():
    service = _make_service()
    multilingual = (
        "# プロジェクト概要 / Project Overview\n\n"
        "- Budget: ¥1,500,000 (not refundable)\n"
        "- Contact: José García — موعد التسليم: 2026-10-15\n"
    )
    result = service.convert_bytes(multilingual.encode("utf-8"), filename="brief.md")
    assert result.converter_name == "markdown"
    assert "プロジェクト概要" in result.markdown
    assert "¥1,500,000" in result.markdown
    assert "José García" in result.markdown
    assert "موعد التسليم: 2026-10-15" in result.markdown
    _assert_valid_segments(result)


def test_crlf_line_endings_and_control_character_cleanup():
    service = _make_service()
    raw = "First line.\r\n\x07\x0b    Indented line, with punctuation!\r\n\r\nThird line.\r"
    result = service.convert_bytes(raw.encode("utf-8"), filename="crlf.txt")
    assert "\r" not in result.markdown
    assert "\x07" not in result.markdown
    assert "\x0b" not in result.markdown
    assert "    Indented line, with punctuation!" in result.markdown
    assert any(w.code == "control_characters_removed" for w in result.warnings)
    _assert_valid_segments(result)


def test_markdown_preserves_headings_lists_code_blocks_tables_and_links():
    service = _make_service()
    md = (
        "# Scope\n\n"
        "- Must NOT use legacy auth\n"
        "- Deadline: 2026-09-01\n\n"
        "```python\n"
        "def budget():\n"
        "    # keep blank line inside code block\n"
        "\n"
        "    return '$25,000'\n"
        "```\n\n"
        "| Item | Cost |\n"
        "| --- | --- |\n"
        "| Hosting | $200/mo |\n\n"
        "See [architecture spec](https://example.com/spec)."
    )
    for ext in (".md", ".markdown"):
        result = service.convert_bytes(md.encode("utf-8"), filename=f"spec{ext}")
        assert result.converter_name == "markdown"
        assert result.detected_mime_type == "text/markdown"
        assert result.markdown == md
        _assert_valid_segments(result)
        # Code block with internal blank line stays a single segment.
        assert any("def budget():" in seg.text and "return '$25,000'" in seg.text for seg in result.segments)


def test_csv_conversion_preserves_values_quoted_commas_multiline_and_escapes_pipes():
    service = _make_service()
    csv_payload = (
        'ID,Location,Budget,Deadline,Notes\r\n'
        '00123,"Austin, TX","$45,000.00",2026-12-31,"Must NOT exceed cap\r\nIncludes A | B"\r\n'
        '00456,"Paris, France","€12,500",2027-01-15,"Phase 2 | optional"\r\n'
    )
    result = service.convert_bytes(csv_payload.encode("utf-8-sig"), filename="budget.csv")
    assert result.converter_name == "csv"
    assert result.detected_mime_type == "text/csv"

    expected_lines = [
        "| ID | Location | Budget | Deadline | Notes |",
        "| --- | --- | --- | --- | --- |",
        "| 00123 | Austin, TX | $45,000.00 | 2026-12-31 | Must NOT exceed cap<br>Includes A \\| B |",
        "| 00456 | Paris, France | €12,500 | 2027-01-15 | Phase 2 \\| optional |",
    ]
    assert result.markdown == "\n".join(expected_lines)
    _assert_valid_segments(result)
    assert len(result.segments) == 3  # header + 2 data rows


def test_empty_binary_and_malformed_csv_inputs_raise_typed_errors():
    service = _make_service()

    # Empty / BOM-only / whitespace-only
    for payload, name in [
        (b"", "empty.txt"),
        (b"\xef\xbb\xbf", "bom_only.txt"),
        (b"\xff\xfe", "utf16_bom_only.txt"),
        ("   \r\n\t  ".encode("utf-16"), "utf16_blank.txt"),
        (b"\n\n", "empty.csv"),
        (b",,,\n,,,\n", "blank_cells.csv"),
    ]:
        with pytest.raises(EmptyInputError):
            service.convert_bytes(payload, filename=name)

    # Binary files masquerading as text/csv
    for binary_payload, name in [
        (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "image.txt"),
        (b"PK\x03\x04\x14\x00\x00\x00", "archive.csv"),
        (b"hello\x00world", "nulls.txt"),
        (bytes(range(1, 31)) * 5, "controls.txt"),
    ]:
        with pytest.raises(InvalidFileError):
            service.convert_bytes(binary_payload, filename=name)

    # Malformed CSV (unclosed quote)
    with pytest.raises(InvalidFileError, match="Malformed CSV"):
        service.convert_bytes(b'col1,col2\n"unclosed,123\n', filename="broken.csv")

    # Ragged CSV rows pad missing cells with a warning rather than crashing.
    ragged = service.convert_bytes(b"a,b,c\n1,2\n", filename="ragged.csv")
    assert "| 1 | 2 |  |" in ragged.markdown
    assert any(w.code == "inconsistent_csv_columns" for w in ragged.warnings)
