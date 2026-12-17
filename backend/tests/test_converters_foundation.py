"""Unit tests for Phase 1: independent conversion contracts, validation, and registry."""

from __future__ import annotations

import subprocess
import sys
import time

import pytest
from pydantic import ValidationError

from app.analysis.ingest import UnsupportedUpload, extract_text
from app.config import Settings
from app.converters import (
    BaseConverter,
    ConversionFailedError,
    ConversionResult,
    ConversionService,
    ConversionTimeoutError,
    ConversionWarning,
    ConverterRegistry,
    EmptyInputError,
    FileSizeLimitError,
    InvalidFileError,
    MissingDependencyError,
    SourceSegment,
    SourceType,
    UnsupportedFormatError,
    ValidatedInput,
    sanitize_filename,
    validate_input,
)


class FakeTextConverter(BaseConverter):
    """Minimal fake converter for testing registry dispatch and normalization."""

    name = "fake_text"
    supported_source_types = (SourceType.TEXT,)
    supported_extensions = (".txt", ".md")
    supported_mime_types = ("text/plain", "text/markdown")

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        raw = validated_input.content.decode("utf-8")
        # Intentionally include CRLF and extra blank lines to test offset remapping.
        markdown = f"\r\n# Heading\r\n\r\n\r\n{raw}\r\n"
        heading_start = markdown.index("# Heading")
        heading_end = heading_start + len("# Heading")
        body_start = markdown.index(raw)
        body_end = body_start + len(raw)
        return ConversionResult(
            markdown=markdown,
            original_filename=validated_input.safe_filename,
            detected_mime_type=validated_input.mime_type,
            source_type=validated_input.source_type,
            converter_name=self.name,
            character_count=len(markdown),
            conversion_duration_seconds=0.001,
            warnings=[
                ConversionWarning(code="fake_warning", message="Sample warning", severity="info")
            ],
            segments=[
                SourceSegment(
                    text="# Heading",
                    start_offset=heading_start,
                    end_offset=heading_end,
                    section_heading="Heading",
                    paragraph_index=0,
                ),
                SourceSegment(
                    text=raw,
                    start_offset=body_start,
                    end_offset=body_end,
                    section_heading="Heading",
                    paragraph_index=1,
                ),
            ],
        )


class FailingConverter(BaseConverter):
    name = "failing"
    supported_source_types = (SourceType.TEXT,)
    supported_extensions = (".txt",)

    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        raise self._exc


class SlowConverter(BaseConverter):
    name = "slow"
    supported_source_types = (SourceType.TEXT,)
    supported_extensions = (".txt",)

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        time.sleep(0.25)
        raise AssertionError("Should have timed out before reaching this line")


def test_independent_import_does_not_load_heavy_models():
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; "
                "import app.converters; "
                "assert 'spacy' not in sys.modules, 'spacy loaded'; "
                "assert 'google.genai' not in sys.modules, 'google.genai loaded'"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_registry_selection_and_management():
    registry = ConverterRegistry()
    fake = FakeTextConverter()
    registry.register(fake)

    with pytest.raises(ValueError, match="already registered"):
        registry.register(fake)

    registry.register(fake, replace=True)
    assert registry.get("fake_text") is fake
    assert registry.list_converters() == [fake]

    validated = validate_input(b"Budget is $12,500 by 2026-12-31.", filename="notes.txt")
    assert registry.resolve(validated) is fake

    pdf_validated = validate_input(b"%PDF-1.4\n...", filename="brief.pdf")
    with pytest.raises(UnsupportedFormatError):
        registry.resolve(pdf_validated)

    registry.unregister("fake_text")
    assert registry.get("fake_text") is None


def test_service_normalizes_markdown_and_remaps_segment_offsets():
    registry = ConverterRegistry()
    registry.register(FakeTextConverter())
    service = ConversionService(registry=registry, settings=Settings())

    payload = b"Must NOT exceed $45,000 before 2027-01-15."
    result = service.convert_bytes(payload, filename="../../client/brief.txt")

    assert result.original_filename == "brief.txt"
    assert result.detected_mime_type == "text/plain"
    assert result.source_type == SourceType.TEXT
    assert result.converter_name == "fake_text"
    assert result.character_count == len(result.markdown)
    assert "\r" not in result.markdown
    assert "\n\n\n" not in result.markdown
    assert result.markdown == "# Heading\n\nMust NOT exceed $45,000 before 2027-01-15."

    assert len(result.segments) == 2
    for seg in result.segments:
        assert result.markdown[seg.start_offset : seg.end_offset] == seg.text

    metadata = result.to_source_metadata(byte_size=len(payload))
    assert metadata.byte_size == len(payload)
    assert metadata.converter_name == "fake_text"


def test_validation_rejects_empty_oversize_and_corrupt_inputs():
    with pytest.raises(EmptyInputError):
        validate_input(b"", filename="empty.txt")

    with pytest.raises(EmptyInputError):
        validate_input(b"   \n\t  ", filename="blank.txt")

    with pytest.raises(FileSizeLimitError):
        validate_input(b"hello world", filename="small.txt", max_bytes_override=5)

    with pytest.raises(InvalidFileError):
        validate_input(b"not a pdf", filename="fake.pdf")

    with pytest.raises(InvalidFileError):
        validate_input(b"not a zip", filename="fake.docx")

    with pytest.raises(InvalidFileError):
        validate_input(b"not a wav", filename="fake.wav")

    with pytest.raises(InvalidFileError):
        validate_input(b"hello\x00world", filename="binary.txt")

    with pytest.raises(InvalidFileError):
        validate_input(b"hello", filename="notes.txt", declared_mime_type="application/pdf")

    with pytest.raises(UnsupportedFormatError):
        validate_input(b"data", filename="archive.xyz")


def test_sanitize_filename_prevents_traversal_and_preserves_extension():
    assert sanitize_filename(None) is None
    assert sanitize_filename("  ") is None
    assert sanitize_filename("../../../etc/passwd.txt") == "passwd.txt"
    assert sanitize_filename(r"C:\Users\Client\brief<1>.docx") == "brief_1_.docx"

    long_name = ("a" * 300) + ".pdf"
    sanitized = sanitize_filename(long_name, max_length=32)
    assert sanitized is not None
    assert len(sanitized) <= 32
    assert sanitized.endswith(".pdf")

    with pytest.raises(InvalidFileError):
        sanitize_filename("..")
    with pytest.raises(InvalidFileError):
        sanitize_filename("bad\x00name.txt")


def test_contract_validation_enforces_offsets_and_counts():
    with pytest.raises(ValidationError):
        SourceSegment(text="abc", start_offset=5, end_offset=5)

    with pytest.raises(ValidationError):
        SourceSegment(text="abc", start_offset=0, end_offset=3, audio_start_seconds=5.0, audio_end_seconds=2.0)

    with pytest.raises(ValidationError):
        ConversionResult(
            markdown="hello",
            detected_mime_type="text/plain",
            source_type=SourceType.TEXT,
            converter_name="fake",
            character_count=99,
            conversion_duration_seconds=0.01,
        )

    with pytest.raises(ValidationError):
        ConversionResult(
            markdown="hello",
            detected_mime_type="text/plain",
            source_type=SourceType.TEXT,
            converter_name="fake",
            character_count=5,
            conversion_duration_seconds=0.01,
            segments=[SourceSegment(text="hello!", start_offset=0, end_offset=6)],
        )


def test_service_propagates_typed_errors_and_timeouts():
    registry = ConverterRegistry()
    registry.register(FailingConverter(MissingDependencyError("pymupdf is not installed")))
    service = ConversionService(registry=registry, settings=Settings())

    with pytest.raises(MissingDependencyError, match="pymupdf"):
        service.convert_bytes(b"hello", filename="test.txt")

    registry.register(FailingConverter(RuntimeError("boom")), replace=True)
    with pytest.raises(ConversionFailedError, match="RuntimeError"):
        service.convert_bytes(b"hello", filename="test.txt")

    registry.unregister("failing")
    registry.register(SlowConverter(), replace=True)
    with pytest.raises(ConversionTimeoutError):
        service.convert_bytes(b"hello", filename="test.txt", timeout_seconds=0.05)


def test_legacy_ingest_remains_unchanged():
    assert extract_text("note.txt", b"  Hello  ") == "Hello"
    with pytest.raises(UnsupportedUpload):
        extract_text("doc.pdf", b"%PDF-1.4")
