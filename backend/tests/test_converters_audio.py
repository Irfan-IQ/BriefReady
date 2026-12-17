"""Phase 5 audio conversion tests without a model download or GPU."""

from __future__ import annotations

import sys
import asyncio
import builtins
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.converters import (
    AudioConverter,
    ConversionService,
    EmptyInputError,
    FakeTranscriptionProvider,
    FasterWhisperProvider,
    InvalidFileError,
    MissingDependencyError,
    ModelUnavailableError,
    SourceType,
    Transcription,
    TranscriptSegment,
    create_default_registry,
    validate_input,
)


def _wav() -> bytes:
    return b"RIFF" + b"\x00" * 4 + b"WAVEfmt " + b"\x00" * 32


@pytest.fixture(autouse=True)
def clear_stub_model_cache():
    FasterWhisperProvider._models.clear()
    yield
    FasterWhisperProvider._models.clear()


def test_audio_converter_registry_offsets_language_and_quality_warnings():
    fake = FakeTranscriptionProvider(Transcription(
        segments=(
            TranscriptSegment(2.0, 3.0, "  दूसरा वाक्य  ", avg_logprob=-1.2),
            TranscriptSegment(0.0, 1.0, "  पहला वाक्य  ", compression_ratio=2.8),
        ),
        language="hi",
        duration_seconds=3.5,
    ))
    registry = create_default_registry()
    registry.register(AudioConverter(fake), replace=True)
    result = ConversionService(registry).convert_bytes(_wav(), filename="voice.wav", source_type_hint=SourceType.VOICE)
    assert result.source_type == SourceType.VOICE
    assert result.detected_language == "hi"
    assert result.audio_duration_seconds == 3.5
    assert result.markdown.startswith("[00:00:00.000–00:00:01.000] पहला वाक्य")
    assert [result.markdown[s.start_offset:s.end_offset] for s in result.segments] == ["पहला वाक्य", "दूसरा वाक्य"]
    assert [s.audio_start_seconds for s in result.segments] == [0.0, 2.0]
    assert {w.code for w in result.warnings} == {"segments_reordered", "uncertain_transcription"}
    assert "probabilities" in result.warnings[-1].message
    assert fake.calls == [(_wav(), None)]


def test_explicit_language_override_and_silence():
    fake = FakeTranscriptionProvider(Transcription((TranscriptSegment(0, 1, "hola"),), language="es"))
    converter = AudioConverter(fake)
    source = validate_input(_wav(), filename="sample.wav")
    assert converter.convert_with_language(source, language="es").detected_language == "es"
    assert fake.calls[0][1] == "es"
    fake.result = Transcription(())
    with pytest.raises(EmptyInputError, match="no transcribed speech"):
        converter.convert(source)


def test_common_audio_extensions_are_registered():
    registry = create_default_registry()
    audio = registry.get("audio")
    assert isinstance(audio, AudioConverter)
    assert {".mp3", ".wav", ".m4a", ".ogg", ".flac"}.issubset(audio.supported_extensions)


def test_model_is_loaded_once_and_transcription_is_materialized(monkeypatch):
    created = []
    calls = []

    class StubModel:
        def __init__(self, model, **kwargs):
            time.sleep(0.02)
            created.append((model, kwargs))

        def transcribe(self, stream, **kwargs):
            calls.append(kwargs)
            assert stream.read() == b"audio"
            stream.seek(0)

            def segments():
                assert not stream.closed
                yield SimpleNamespace(start=0, end=1, text="bonjour", avg_logprob=-0.2,
                                      no_speech_prob=0.1, compression_ratio=1.0)

            return segments(), SimpleNamespace(language="fr", duration=1.0)

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=StubModel))
    provider = FasterWhisperProvider(Settings(whisper_model="base", whisper_device="cpu", whisper_compute_type="int8"))
    other_provider = FasterWhisperProvider(Settings(whisper_model="base", whisper_device="cpu", whisper_compute_type="int8"))
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda i: (provider if i % 2 else other_provider).transcribe(b"audio"), range(8)))
    assert len(created) == 1
    assert created[0][0] == "base"
    assert created[0][1]["device"] == "cpu"
    assert all(result.language == "fr" and result.segments[0].text == "bonjour" for result in results)
    assert all(call["task"] == "transcribe" and call["vad_filter"] is True and call["language"] is None for call in calls)


def test_unavailable_model_and_invalid_audio_are_typed(monkeypatch):
    class BrokenModel:
        def __init__(self, *args, **kwargs):
            raise OSError("missing cache")

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=BrokenModel))
    with pytest.raises(ModelUnavailableError):
        FasterWhisperProvider(Settings(whisper_local_files_only=True)).transcribe(b"audio")

    class BadAudioModel:
        def __init__(self, *args, **kwargs):
            pass

        def transcribe(self, *args, **kwargs):
            raise ValueError("unsupported codec")

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=BadAudioModel))
    with pytest.raises(InvalidFileError, match="codec"):
        FasterWhisperProvider(Settings()).transcribe(b"bad")


def test_invalid_segment_timestamps():
    fake = FakeTranscriptionProvider(Transcription((TranscriptSegment(2, 1, "text"),)))
    with pytest.raises(InvalidFileError, match="timestamps"):
        AudioConverter(fake).convert(validate_input(_wav(), filename="sample.wav"))


def test_missing_optional_dependency_is_explicit(monkeypatch):
    original_import = builtins.__import__

    def without_whisper(name, *args, **kwargs):
        if name == "faster_whisper":
            raise ImportError("not installed")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_whisper)
    with pytest.raises(MissingDependencyError, match="requirements-audio.txt"):
        FasterWhisperProvider(Settings()).transcribe(b"audio")


def test_async_service_bridge():
    fake = FakeTranscriptionProvider(Transcription((TranscriptSegment(0, 1, "hello"),)))
    registry = create_default_registry()
    registry.register(AudioConverter(fake), replace=True)
    result = asyncio.run(ConversionService(registry).convert_bytes_async(_wav(), filename="sample.wav"))
    assert result.segments[0].text == "hello"
