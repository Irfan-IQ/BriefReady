"""Generated-fixture tests for Phase 4 DOCX and legacy DOC conversion."""

from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from app.config import Settings
from app.converters import DocxConverter, EmptyInputError, InvalidFileError, LegacyDocConverter, MissingDependencyError, validate_input


def _payload(build) -> bytes:
    document = Document()
    build(document)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _validated(payload: bytes, filename: str = "fixture.docx"):
    return validate_input(payload, filename=filename)


def _add_hyperlink(paragraph, text: str, url: str):
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), paragraph.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True))
    run = OxmlElement("w:r")
    node = OxmlElement("w:t")
    node.text = text
    run.append(node)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def test_preserves_body_order_headings_lists_unicode_formatting_and_offsets():
    def build(document):
        document.add_heading("Requirements", level=1)
        paragraph = document.add_paragraph()
        bold = paragraph.add_run("Bold ")
        bold.bold = True
        italic = paragraph.add_run("Δοκιμή")
        italic.italic = True
        _add_hyperlink(paragraph, "source", "https://example.com")
        document.add_paragraph("Top item", style="List Bullet")
        document.add_paragraph("Nested item", style="List Bullet 2")
        document.add_paragraph("Numbered item", style="List Number")
        document.add_paragraph("After list")

    result = DocxConverter().convert(_validated(_payload(build)))
    assert result.markdown.index("Requirements") < result.markdown.index("Top item") < result.markdown.index("After list")
    assert "# Requirements" in result.markdown
    assert "**Bold**" in result.markdown and "*Δοκιμή*" in result.markdown
    assert "[source](https://example.com)" in result.markdown
    assert "- Top item" in result.markdown
    assert "  - Nested item" in result.markdown
    assert any(segment.paragraph_index == 0 and segment.section_heading == "Requirements" for segment in result.segments)
    for segment in result.segments:
        assert result.markdown[segment.start_offset:segment.end_offset] == segment.text


def test_preserves_paragraph_table_paragraph_body_sequence():
    def build(document):
        document.add_paragraph("Before table")
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Name"
        table.cell(0, 1).text = "Value"
        table.cell(1, 0).text = "Alpha"
        table.cell(1, 1).text = "10"
        document.add_paragraph("After table")

    result = DocxConverter().convert(_validated(_payload(build)))
    assert result.markdown.index("Before table") < result.markdown.index("| Name | Value |") < result.markdown.index("After table")
    assert "| Alpha | 10 |" in result.markdown


def test_headers_and_footers_are_deduplicated_and_merged_cells_warn():
    def build(document):
        section = document.sections[0]
        section.header.paragraphs[0].text = "Company Header"
        section.footer.paragraphs[0].text = "Company Footer"
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).merge(table.cell(0, 1)).text = "Merged"
        table.cell(1, 0).text = "A"
        table.cell(1, 1).text = "B"

    result = DocxConverter().convert(_validated(_payload(build)))
    assert result.markdown.count("Company Header") == 1
    assert result.markdown.count("Company Footer") == 1
    assert any(w.code == "ambiguous_merged_table" for w in result.warnings)


def test_malformed_and_empty_docx_are_rejected():
    with pytest.raises(InvalidFileError):
        DocxConverter().convert(_validated(b"PK\x03\x04not-a-zip"))

    empty = Document()
    buffer = BytesIO()
    empty.save(buffer)
    with pytest.raises(EmptyInputError):
        DocxConverter().convert(_validated(buffer.getvalue()))


def test_legacy_doc_adapter_reports_missing_libreoffice():
    payload = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1legacy"
    with patch("app.converters.docx_converter.shutil.which", return_value=None):
        with pytest.raises(MissingDependencyError, match="LibreOffice"):
            LegacyDocConverter(Settings(conversion_legacy_doc_enabled=True)).convert(_validated(payload, "legacy.doc"))


def test_legacy_doc_adapter_uses_isolated_subprocess_and_docx_converter():
    legacy = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1legacy"
    converted = _payload(lambda document: document.add_paragraph("Converted legacy document"))

    def fake_run(command, **kwargs):
        output_dir = command[command.index("--outdir") + 1]
        with open(f"{output_dir}\\source.docx", "wb") as handle:
            handle.write(converted)
        return type("Completed", (), {"returncode": 0, "stdout": b"", "stderr": b""})()

    class MockTemporaryDirectory:
        def __enter__(self):
            self.path = Path.cwd()
            return str(self.path)

        def __exit__(self, *_):
            for name in ("source.doc", "source.docx"):
                Path(name).unlink(missing_ok=True)

    with patch("app.converters.docx_converter.shutil.which", return_value="soffice"):
        with patch("app.converters.docx_converter.subprocess.run", side_effect=fake_run) as run:
            with patch("app.converters.docx_converter.tempfile.TemporaryDirectory", return_value=MockTemporaryDirectory()):
                result = LegacyDocConverter(Settings(conversion_legacy_doc_enabled=True)).convert(_validated(legacy, "legacy.doc"))
    assert "Converted legacy document" in result.markdown
    assert result.converter_name == "doc"
    kwargs = run.call_args.kwargs
    assert kwargs["shell"] is False
    assert "timeout" in kwargs
