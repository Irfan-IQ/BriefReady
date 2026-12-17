"""Phase 8 fidelity, isolation, failure, and optional-dependency regression tests."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import Settings
from app.converters import (
    AudioConverter,
    ConversionService,
    FakeTranscriptionProvider,
    SourceType,
    Transcription,
    TranscriptSegment,
    create_default_registry,
)
from app.converters.errors import ConversionFailedError
from app.converters.registry import ConverterRegistry
from app.converters.base import BaseConverter
from app.converters.contracts import ConversionResult, ValidatedInput


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "shared" / "fixtures" / "conversion"


def test_client_requirement_fixture_preserves_fidelity_and_final_offsets() -> None:
    source = (FIXTURE / "client-requirements.md").read_bytes()
    result = ConversionService(create_default_registry(), settings=Settings(analysis_provider="mock")).convert_bytes(
        source, filename="client-requirements.md", declared_mime_type="text/markdown"
    )
    for detail in ("Mandatory", "Optional", "Do **not**", "$12,500", "€99", "2027-03-15", "<= 2 seconds", "हिन्दी", "日本語", "| CSV export |", "   - **No**"):
        assert detail in result.markdown
    assert result.character_count == len(result.markdown)
    for segment in result.segments:
        assert result.markdown[segment.start_offset:segment.end_offset] == segment.text


def test_audio_fixture_preserves_timestamps_and_words_without_interpretation() -> None:
    payload = json.loads((FIXTURE / "audio-transcript.json").read_text(encoding="utf-8"))
    transcription = Transcription(
        segments=tuple(TranscriptSegment(**segment) for segment in payload["segments"]),
        language=payload["language"], duration_seconds=payload["duration_seconds"],
    )
    audio = AudioConverter(FakeTranscriptionProvider(transcription), settings=Settings(analysis_provider="mock"))
    registry = ConverterRegistry(); registry.register(audio)
    sample_rate = 16000; data_size = sample_rate * 2
    wav = (b"RIFF" + struct.pack("<I", 36 + data_size) + b"WAVE"
           + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, sample_rate, sample_rate * 2, 2, 16)
           + struct.pack("<4sI", b"data", data_size) + b"\x00" * data_size)
    result = ConversionService(registry, settings=Settings(analysis_provider="mock")).convert_bytes(
        wav, filename="requirements.wav", declared_mime_type="audio/wav", source_type_hint=SourceType.VOICE
    )
    assert "[00:00:00.000–00:00:04.200]" in result.markdown
    assert "mandatory feature is CSV export" in result.markdown
    assert "Optional dark mode is not required" in result.markdown
    assert result.audio_duration_seconds == 12.5
    for segment in result.segments:
        assert result.markdown[segment.start_offset:segment.end_offset] == segment.text


def test_unexpected_converter_failure_is_not_a_success() -> None:
    class BrokenConverter(BaseConverter):
        name = "broken"
        supported_source_types = (SourceType.TEXT,)
        supported_extensions = (".txt",)
        supported_mime_types = ("text/plain",)

        def convert(self, validated_input: ValidatedInput) -> ConversionResult:
            raise RuntimeError("boom")

    registry = ConverterRegistry(); registry.register(BrokenConverter())
    with pytest.raises(ConversionFailedError) as exc_info:
        ConversionService(registry, settings=Settings(analysis_provider="mock")).convert_bytes(b"hello", filename="x.txt")
    assert exc_info.value.code == "conversion_failed"


def test_analysis_imports_are_not_required_by_converter_package() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import sys; import app.converters; print('app.analysis' in sys.modules)"],
        cwd=ROOT / "backend", capture_output=True, text=True, check=True,
    )
    assert result.stdout.strip() == "False"


def test_optional_whisper_ocr_libreoffice_are_not_loaded_at_startup() -> None:
    code = (
        "import sys; from app.main import app; "
        "print(any(name == 'faster_whisper' or name.startswith('pytesseract') or name == 'docx' for name in sys.modules))"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT / "backend", capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"
