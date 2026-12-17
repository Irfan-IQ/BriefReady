"""Phase 6 tests: browser voice compatibility, duration limits, bounded concurrency, and honest timeouts."""

from __future__ import annotations

import asyncio
import struct
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.converters import (
    AudioConverter,
    AudioDurationLimitError,
    ConversionService,
    ConversionTimeoutError,
    ConverterRegistry,
    EmptyInputError,
    FakeTranscriptionProvider,
    FasterWhisperProvider,
    FileSizeLimitError,
    InvalidFileError,
    SourceType,
    Transcription,
    TranscriptionOverloadError,
    TranscriptSegment,
    probe_audio_duration,
)


def _wav_bytes(duration_seconds: float = 1.0, sample_rate: int = 16000) -> bytes:
    channels = 1
    bits_per_sample = 16
    byte_rate = sample_rate * channels * (bits_per_sample // 8)
    block_align = channels * (bits_per_sample // 8)
    data_size = int(duration_seconds * byte_rate)
    riff_size = 36 + data_size
    fmt_chunk = struct.pack(
        "<4sIHHIIHH",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
    )
    data_header = struct.pack("<4sI", b"data", data_size)
    return b"RIFF" + struct.pack("<I", riff_size) + b"WAVE" + fmt_chunk + data_header + (b"\x00" * min(data_size, 64))


def _ogg_opus_bytes(duration_seconds: float = 1.0) -> bytes:
    # Page 0: OpusHead (48 kHz, pre_skip=0)
    opus_head = b"OpusHead" + struct.pack("<BBHIHB", 1, 2, 0, 48000, 0, 0)
    page0 = (
        b"OggS"
        + struct.pack("<BBQIIIB", 0, 2, 0, 1, 0, 0, 1)
        + bytes([len(opus_head)])
        + opus_head
    )
    # Page 1: final granule_position = duration_seconds * 48000
    granule = int(duration_seconds * 48000)
    payload = b"\x00\x01\x02\x03"
    page1 = (
        b"OggS"
        + struct.pack("<BBQIIIB", 0, 4, granule, 1, 1, 0, 1)
        + bytes([len(payload)])
        + payload
    )
    return page0 + page1


def _webm_bytes(duration_seconds: float | None = 1.0) -> bytes:
    def _vint_size(n: int) -> bytes:
        return bytes([0x80 | n])

    if duration_seconds is not None:
        dur_elem = b"\x44\x89" + _vint_size(8) + struct.pack(">d", duration_seconds * 1000.0)
        info_elem = b"\x15\x49\xa9\x66" + _vint_size(len(dur_elem)) + dur_elem
    else:
        tscale = b"\x2a\xd7\xb1" + _vint_size(3) + (1_000_000).to_bytes(3, "big")
        info_elem = b"\x15\x49\xa9\x66" + _vint_size(len(tscale)) + tscale
    seg_elem = b"\x18\x53\x80\x67" + _vint_size(len(info_elem)) + info_elem
    ebml_header = b"\x1a\x45\xdf\xa3" + _vint_size(4) + b"\x42\x86\x81\x01"
    return ebml_header + seg_elem


def _mp4_bytes(duration_seconds: float = 1.0, timescale: int = 1000) -> bytes:
    ftyp = struct.pack(">I4s4sI", 16, b"ftyp", b"isom", 0)
    mvhd_payload = struct.pack(">I8xII", 0, timescale, int(duration_seconds * timescale))
    mvhd = struct.pack(">I4s", 8 + len(mvhd_payload), b"mvhd") + mvhd_payload
    return ftyp + mvhd


def _service_with_provider(provider, settings: Settings | None = None) -> ConversionService:
    cfg = settings or Settings()
    registry = ConverterRegistry()
    registry.register(AudioConverter(provider, settings=cfg))
    return ConversionService(registry, settings=cfg)


@pytest.mark.parametrize(
    ("payload", "declared_mime", "filename", "expected_mime"),
    [
        (_webm_bytes(1.5), "audio/webm", "voice.webm", "audio/webm"),
        (_webm_bytes(1.5), "audio/webm;codecs=opus", None, "audio/webm"),
        (_webm_bytes(1.5), "video/webm", None, "audio/webm"),
        (_ogg_opus_bytes(1.5), "audio/ogg", "voice.ogg", "audio/ogg"),
        (_ogg_opus_bytes(1.5), "audio/ogg;codecs=opus", None, "audio/ogg"),
        (_mp4_bytes(1.5), "audio/mp4", None, "audio/mp4"),
        (_wav_bytes(1.5), "audio/wav", "voice.wav", "audio/wav"),
    ],
)
def test_browser_voice_containers_and_mime_types(payload, declared_mime, filename, expected_mime):
    fake = FakeTranscriptionProvider(Transcription((TranscriptSegment(0.0, 1.2, "Browser voice note"),), language="en"))
    service = _service_with_provider(fake)

    result = service.convert_bytes(
        payload,
        filename=filename,
        declared_mime_type=declared_mime,
        source_type_hint=SourceType.VOICE,
    )

    assert result.source_type == SourceType.VOICE
    assert result.detected_mime_type == expected_mime
    assert result.to_source_metadata(byte_size=len(payload)).source_type == SourceType.VOICE
    assert "Browser voice note" in result.markdown
    assert len(fake.calls) == 1


def test_actual_container_format_overrides_mislabeled_mime_and_rejects_non_audio():
    fake = FakeTranscriptionProvider(Transcription((TranscriptSegment(0.0, 1.0, "Actual wav"),)))
    service = _service_with_provider(fake)

    # WAV bytes misdeclared as audio/webm;codecs=opus still succeed with detected actual MIME.
    result = service.convert_bytes(
        _wav_bytes(1.0),
        declared_mime_type="audio/webm;codecs=opus",
        source_type_hint=SourceType.VOICE,
    )
    assert result.detected_mime_type == "audio/wav"
    assert result.source_type == SourceType.VOICE

    # Non-audio payload claiming to be audio/webm;codecs=opus must fail.
    with pytest.raises(InvalidFileError):
        service.convert_bytes(
            b"<html>not audio</html>",
            declared_mime_type="audio/webm;codecs=opus",
            source_type_hint=SourceType.VOICE,
        )


def test_uploaded_audio_and_browser_voice_share_provider_with_distinct_metadata():
    fake = FakeTranscriptionProvider(Transcription((TranscriptSegment(0.0, 1.0, "Shared provider"),), duration_seconds=1.0))
    service = _service_with_provider(fake)

    audio_res = service.convert_bytes(_wav_bytes(1.0), filename="upload.wav", source_type_hint=SourceType.AUDIO)
    voice_res = service.convert_bytes(_ogg_opus_bytes(1.0), declared_mime_type="audio/ogg", source_type_hint=SourceType.VOICE)

    assert len(fake.calls) == 2
    assert audio_res.source_type == SourceType.AUDIO
    assert voice_res.source_type == SourceType.VOICE
    assert audio_res.to_source_metadata(byte_size=100).source_type == SourceType.AUDIO
    assert voice_res.to_source_metadata(byte_size=100).source_type == SourceType.VOICE


@pytest.mark.parametrize(
    "oversized_duration_payload",
    [
        _wav_bytes(120.0),
        _ogg_opus_bytes(120.0),
        _webm_bytes(120.0),
        _mp4_bytes(120.0),
    ],
)
def test_duration_limit_blocks_compressed_audio_before_transcription(oversized_duration_payload):
    fake = FakeTranscriptionProvider(Transcription((TranscriptSegment(0.0, 1.0, "Should not run"),)))
    cfg = Settings(conversion_max_audio_duration_seconds=30.0)
    service = _service_with_provider(fake, settings=cfg)

    with pytest.raises(AudioDurationLimitError) as exc_info:
        service.convert_bytes(oversized_duration_payload, source_type_hint=SourceType.VOICE)

    assert exc_info.value.http_status == 413
    assert fake.calls == []


def test_upload_size_limit_is_enforced_for_voice():
    fake = FakeTranscriptionProvider(Transcription((TranscriptSegment(0.0, 1.0, "ok"),)))
    cfg = Settings(conversion_max_audio_bytes=100)
    service = _service_with_provider(fake, settings=cfg)

    with pytest.raises(FileSizeLimitError) as exc_info:
        service.convert_bytes(_ogg_opus_bytes(1.0) + b"\x00" * 100, declared_mime_type="audio/ogg", source_type_hint=SourceType.VOICE)

    assert exc_info.value.http_status == 413
    assert fake.calls == []


def test_pyav_probe_handles_missing_duration_header_early_abort_and_cleanup(monkeypatch):
    closed_containers: list[bool] = []

    class FakePacket:
        def __init__(self, duration: int, pts: int = 1, size: int = 10) -> None:
            self.duration = duration
            self.pts = pts
            self.dts = pts
            self.size = size

    class FakeContainer:
        def __init__(self, packets, has_audio: bool = True) -> None:
            self.duration = None  # MediaRecorder WebM often omits container duration
            self.format = SimpleNamespace(name="matroska,webm")
            audio_streams = [SimpleNamespace(duration=None, time_base=0.001)] if has_audio else []
            self.streams = SimpleNamespace(audio=audio_streams)
            self._packets = packets

        def demux(self, _stream):
            for pkt in self._packets:
                yield pkt

        def close(self):
            closed_containers.append(True)

    # 1. Aborts early when packet sum exceeds 5s even without duration header
    packets = [FakePacket(3000), FakePacket(3000), FakePacket(3000)]
    monkeypatch.setitem(
        sys.modules,
        "av",
        SimpleNamespace(TIME_BASE=1_000_000, open=lambda *_a, **_kw: FakeContainer(packets)),
    )
    with pytest.raises(AudioDurationLimitError):
        probe_audio_duration(_webm_bytes(None), max_duration_seconds=5.0)
    assert len(closed_containers) == 1

    # 2. Rejects video-only container with no audio stream and still closes container
    monkeypatch.setitem(
        sys.modules,
        "av",
        SimpleNamespace(TIME_BASE=1_000_000, open=lambda *_a, **_kw: FakeContainer([], has_audio=False)),
    )
    with pytest.raises(InvalidFileError, match="audio stream"):
        probe_audio_duration(_webm_bytes(1.0), max_duration_seconds=5.0)
    assert len(closed_containers) == 2

    # 3. Interrupted stream (EOF after partial packets) returns decoded prefix duration
    def _interrupted_demux(_stream):
        yield FakePacket(1200)
        raise EOFError("truncated stream")

    interrupted = FakeContainer([])
    interrupted.demux = _interrupted_demux
    monkeypatch.setitem(
        sys.modules,
        "av",
        SimpleNamespace(TIME_BASE=1_000_000, open=lambda *_a, **_kw: interrupted),
    )
    probe = probe_audio_duration(_webm_bytes(None), max_duration_seconds=5.0)
    assert probe.duration_seconds == pytest.approx(1.2)
    assert len(closed_containers) == 3


def test_short_recording_silence_and_noise_warnings():
    # Short recording with speech succeeds
    short_provider = FakeTranscriptionProvider(
        Transcription((TranscriptSegment(0.0, 0.25, "Yes"),), duration_seconds=0.25)
    )
    res = _service_with_provider(short_provider).convert_bytes(
        _wav_bytes(0.25), declared_mime_type="audio/wav", source_type_hint=SourceType.VOICE
    )
    assert res.audio_duration_seconds == 0.25
    assert "Yes" in res.markdown

    # Silence / whitespace raises EmptyInputError
    silent_provider = FakeTranscriptionProvider(Transcription((TranscriptSegment(0.0, 1.0, "   "),)))
    with pytest.raises(EmptyInputError):
        _service_with_provider(silent_provider).convert_bytes(
            _wav_bytes(1.0), declared_mime_type="audio/wav", source_type_hint=SourceType.VOICE
        )

    # Background noise / low confidence emits uncertain_transcription warning
    noisy_provider = FakeTranscriptionProvider(
        Transcription((TranscriptSegment(0.0, 1.0, "unclear", no_speech_prob=0.85),), duration_seconds=1.0)
    )
    noisy_res = _service_with_provider(noisy_provider).convert_bytes(
        _wav_bytes(1.0), declared_mime_type="audio/wav", source_type_hint=SourceType.VOICE
    )
    assert any(w.code == "uncertain_transcription" for w in noisy_res.warnings)


def test_bounded_concurrency_and_async_non_blocking():
    entered = threading.Event()
    release = threading.Event()
    active_lock = threading.Lock()
    active_count = 0

    class BlockingProvider:
        def transcribe(self, audio: bytes, *, language: str | None = None) -> Transcription:
            nonlocal active_count
            with active_lock:
                active_count += 1
                if active_count == 2:
                    entered.set()
            release.wait(timeout=5.0)
            with active_lock:
                active_count -= 1
            return Transcription((TranscriptSegment(0.0, 0.5, "done"),), duration_seconds=0.5)

    cfg = Settings(conversion_audio_max_concurrent=2, conversion_audio_timeout_seconds=5.0)
    service = _service_with_provider(BlockingProvider(), settings=cfg)

    async def scenario():
        t1 = asyncio.create_task(service.convert_bytes_async(_wav_bytes(0.5), source_type_hint=SourceType.VOICE))
        t2 = asyncio.create_task(service.convert_bytes_async(_wav_bytes(0.5), source_type_hint=SourceType.VOICE))

        # Event loop remains responsive while worker threads are blocked
        await asyncio.sleep(0.02)
        assert entered.wait(timeout=2.0)

        with pytest.raises(TranscriptionOverloadError) as exc_info:
            await service.convert_bytes_async(_wav_bytes(0.5), source_type_hint=SourceType.VOICE)
        assert exc_info.value.http_status == 503

        release.set()
        r1, r2 = await asyncio.gather(t1, t2)
        assert "done" in r1.markdown and "done" in r2.markdown

        # Capacity is restored after workers finish
        r3 = await service.convert_bytes_async(_wav_bytes(0.5), source_type_hint=SourceType.VOICE)
        assert "done" in r3.markdown

    asyncio.run(scenario())


def test_honest_timeout_retains_capacity_until_abandoned_worker_finishes():
    started = threading.Event()
    allow_finish = threading.Event()
    finished = threading.Event()

    class SlowNativeProvider:
        def __init__(self) -> None:
            self.calls = 0

        def transcribe(self, audio: bytes, *, language: str | None = None) -> Transcription:
            self.calls += 1
            if self.calls == 1:
                started.set()
                allow_finish.wait(timeout=5.0)
                finished.set()
            return Transcription((TranscriptSegment(0.0, 0.5, "ok"),), duration_seconds=0.5)

    cfg = Settings(conversion_audio_max_concurrent=1, conversion_audio_timeout_seconds=0.05)
    provider = SlowNativeProvider()
    service = _service_with_provider(provider, settings=cfg)

    with pytest.raises(ConversionTimeoutError) as exc_info:
        service.convert_bytes(_wav_bytes(0.5), source_type_hint=SourceType.VOICE)
    assert exc_info.value.http_status == 504
    assert started.is_set()

    # Abandoned worker is still running -> capacity MUST NOT be released yet.
    with pytest.raises(TranscriptionOverloadError):
        service.convert_bytes(_wav_bytes(0.5), source_type_hint=SourceType.VOICE)

    # Once the abandoned worker finishes, capacity is released.
    allow_finish.set()
    assert finished.wait(timeout=2.0)
    time.sleep(0.02)

    ok_result = service.convert_bytes(_wav_bytes(0.5), source_type_hint=SourceType.VOICE)
    assert "ok" in ok_result.markdown


def test_faster_whisper_provider_keeps_audio_in_memory_and_closes_stream(monkeypatch):
    FasterWhisperProvider._models.clear()
    streams_seen = []

    class StreamCheckingModel:
        def __init__(self, *args, **kwargs):
            pass

        def transcribe(self, stream, **kwargs):
            streams_seen.append(stream)
            return iter([SimpleNamespace(start=0.0, end=0.5, text="private")]), SimpleNamespace(language="en", duration=0.5)

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=StreamCheckingModel))
    result = FasterWhisperProvider(Settings()).transcribe(b"secret-audio-bytes")
    assert result.segments[0].text == "private"
    assert len(streams_seen) == 1
    assert streams_seen[0].closed
    FasterWhisperProvider._models.clear()
