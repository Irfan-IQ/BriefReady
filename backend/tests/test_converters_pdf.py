"""Generated-fixture tests for Phase 3 structured PDF conversion."""

from io import BytesIO

import pytest

fitz = pytest.importorskip("pymupdf")

from app.config import Settings
from app.converters import ConversionService, EmptyInputError, InvalidFileError, PdfConverter, create_default_registry, validate_input


def _pdf(*pages):
    document = fitz.open()
    for build in pages:
        page = document.new_page(width=600, height=800)
        build(page)
    payload = document.tobytes()
    document.close()
    return payload


def _convert(payload, *, settings=None):
    validated = validate_input(payload, filename="fixture.pdf", settings=settings)
    return PdfConverter(settings=settings).convert(validated)


def test_extracts_pages_headings_lists_and_offsets():
    def first(page):
        page.insert_text((50, 60), "Project Brief", fontsize=20, fontname="hebo")
        page.insert_textbox((50, 100, 550, 220), "First paragraph stays together.\nSecond sentence.", fontsize=12)
        page.insert_text((50, 260), "- First requirement", fontsize=12)
        page.insert_text((50, 280), "- Second requirement", fontsize=12)

    def second(page):
        page.insert_text((50, 60), "Page two content", fontsize=12)

    result = _convert(_pdf(first, second))
    assert "## Project Brief" in result.markdown
    assert "- First requirement" in result.markdown
    assert "Page two content" in result.markdown
    assert [segment.page_number for segment in result.segments] == [1, 1, 1, 1, 2]
    for segment in result.segments:
        assert result.markdown[segment.start_offset:segment.end_offset] == segment.text


def test_table_is_markdown_and_not_duplicated_in_paragraph_text():
    def page_builder(page):
        page.insert_text((50, 50), "Results", fontsize=12)
        for y in (100, 135, 170):
            page.draw_line((50, y), (400, y))
        for x in (50, 200, 400):
            page.draw_line((x, 100), (x, 170))
        page.insert_text((70, 125), "Name", fontsize=11)
        page.insert_text((220, 125), "Score", fontsize=11)
        page.insert_text((70, 160), "Alpha", fontsize=11)
        page.insert_text((220, 160), "10", fontsize=11)

    result = _convert(_pdf(page_builder))
    assert "| Name | Score |" in result.markdown
    assert result.markdown.count("Alpha") == 1


def test_multi_column_layout_keeps_left_column_before_right_column():
    def page_builder(page):
        for y, value in ((100, "Left one"), (140, "Left two"), (100, "Right one"), (140, "Right two")):
            x = 60 if value.startswith("Left") else 340
            page.insert_text((x, y), value, fontsize=12)

    result = _convert(_pdf(page_builder))
    assert result.markdown.index("Left one") < result.markdown.index("Right one")


def test_image_only_and_mixed_pages_warn_without_required_ocr():
    def image_page(page):
        pix = fitz.Pixmap(fitz.csRGB, (0, 0, 80, 80), False)
        pix.clear_with(255)
        page.insert_image((50, 50, 250, 250), pixmap=pix)

    def text_page(page):
        page.insert_text((50, 60), "Embedded text", fontsize=12)

    result = _convert(_pdf(image_page, text_page))
    assert "Embedded text" in result.markdown
    assert any(w.code == "image_only_page" and w.location == "page 1" for w in result.warnings)

    with pytest.raises(EmptyInputError, match="no meaningful embedded text"):
        _convert(_pdf(image_page))


def test_signature_corrupt_encrypted_and_page_limit_fail_explicitly():
    with pytest.raises(InvalidFileError, match="valid PDF header"):
        validate_input(b"not a pdf", filename="bad.pdf")
    with pytest.raises(InvalidFileError, match="corrupt or cannot be opened"):
        _convert(b"%PDF-1.7\ncorrupt")

    encrypted = fitz.open()
    encrypted.new_page().insert_text((50, 50), "secret")
    encrypted_payload = encrypted.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")
    encrypted.close()
    with pytest.raises(InvalidFileError, match="password-protected"):
        _convert(encrypted_payload)

    payload = _pdf(lambda page: page.insert_text((50, 50), "one"), lambda page: page.insert_text((50, 50), "two"))
    with pytest.raises(InvalidFileError, match="page count"):
        _convert(payload, settings=Settings(conversion_pdf_max_pages=1))


def test_default_registry_includes_pdf_without_loading_analysis():
    registry = create_default_registry()
    assert registry.get("pdf") is not None
