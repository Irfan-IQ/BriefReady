"""Pre-transcription audio container probing and duration limit enforcement."""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from io import BytesIO
from typing import Any

from app.converters.errors import AudioDurationLimitError, InvalidFileError


@dataclass(frozen=True)
class AudioProbeResult:
    """Metadata discovered from an audio container before transcription."""

    duration_seconds: float | None = None
    container_format: str | None = None
    has_audio_stream: bool = True


def _raise_if_duration_exceeded(duration_seconds: float | None, max_duration_seconds: float | None) -> None:
    if (
        duration_seconds is not None
        and max_duration_seconds is not None
        and math.isfinite(duration_seconds)
        and duration_seconds > max_duration_seconds
    ):
        raise AudioDurationLimitError(
            f"Audio duration ({duration_seconds:.1f}s) exceeds maximum allowed limit ({max_duration_seconds:.1f}s)",
            details={"duration_seconds": duration_seconds, "max_duration_seconds": max_duration_seconds},
        )


def _probe_with_pyav(av_module: Any, content: bytes, max_duration_seconds: float | None) -> AudioProbeResult:
    stream = BytesIO(content)
    container = None
    try:
        try:
            container = av_module.open(stream, mode="r")
        except Exception as exc:
            raise InvalidFileError("Audio container could not be opened or is corrupt") from exc

        audio_streams = list(getattr(container.streams, "audio", ()))
        if not audio_streams:
            raise InvalidFileError("Media container does not contain an audio stream")

        audio_stream = audio_streams[0]
        container_format = getattr(getattr(container, "format", None), "name", None)

        duration_seconds: float | None = None
        time_base = float(getattr(av_module, "TIME_BASE", 1_000_000))
        if getattr(container, "duration", None) is not None and container.duration > 0:
            duration_seconds = float(container.duration) / time_base
        elif getattr(audio_stream, "duration", None) is not None and getattr(audio_stream, "time_base", None):
            candidate = float(audio_stream.duration) * float(audio_stream.time_base)
            if candidate > 0:
                duration_seconds = candidate

        # Container duration is useful for cheap early rejection, but is not
        # authoritative (especially for MediaRecorder/WebM and malformed files).
        if duration_seconds is not None and math.isfinite(duration_seconds) and duration_seconds > 0:
            _raise_if_duration_exceeded(duration_seconds, max_duration_seconds)

        # Streaming/MediaRecorder containers (e.g. WebM) often omit Duration in headers.
        # Scan packets/frames and abort early as soon as accumulated duration exceeds limit.
        accumulated = 0.0
        saw_packet = False
        stream_tb = float(audio_stream.time_base) if getattr(audio_stream, "time_base", None) else None
        try:
            for packet in container.demux(audio_stream):
                if getattr(packet, "dts", None) is None and getattr(packet, "pts", None) is None and packet.size == 0:
                    continue
                saw_packet = True
                pkt_dur = getattr(packet, "duration", None)
                if pkt_dur is not None and pkt_dur > 0 and stream_tb:
                    accumulated += float(pkt_dur) * stream_tb
                else:
                    for frame in packet.decode():
                        samples = getattr(frame, "samples", 0) or 0
                        sample_rate = getattr(frame, "sample_rate", 0) or 0
                        if samples > 0 and sample_rate > 0:
                            accumulated += samples / float(sample_rate)
                _raise_if_duration_exceeded(accumulated, max_duration_seconds)
        except AudioDurationLimitError:
            raise
        except EOFError as exc:
            if not saw_packet or accumulated <= 0:
                raise InvalidFileError("Audio stream could not be decoded completely") from exc
        except Exception as exc:
            raise InvalidFileError("Audio stream could not be decoded completely") from exc

        return AudioProbeResult(
            duration_seconds=accumulated if saw_packet and accumulated > 0 else duration_seconds,
            container_format=container_format,
            has_audio_stream=True,
        )
    finally:
        if container is not None:
            container.close()
        stream.close()


def _probe_wav_duration(content: bytes) -> float | None:
    if len(content) < 12 or content[:4] != b"RIFF" or content[8:12] != b"WAVE":
        return None
    offset = 12
    byte_rate = 0
    data_size = 0
    while offset + 8 <= len(content):
        chunk_id = content[offset : offset + 4]
        chunk_size = struct.unpack_from("<I", content, offset + 4)[0]
        payload_start = offset + 8
        if chunk_id == b"fmt " and chunk_size >= 16 and payload_start + 16 <= len(content):
            byte_rate = struct.unpack_from("<I", content, payload_start + 8)[0]
        elif chunk_id == b"data":
            available = max(0, len(content) - payload_start)
            data_size = available if chunk_size == 0xFFFFFFFF or chunk_size == 0 else chunk_size
            break
        step = chunk_size + (chunk_size & 1)
        if step <= 0 and chunk_id != b"data":
            break
        offset = payload_start + step
    if byte_rate > 0 and data_size > 0:
        return data_size / float(byte_rate)
    return None


def _probe_ogg_duration(content: bytes) -> float | None:
    if not content.startswith(b"OggS"):
        return None
    offset = 0
    sample_rate = 0
    pre_skip = 0
    max_granule = -1
    while offset + 27 <= len(content):
        if content[offset : offset + 4] != b"OggS":
            break
        granule = struct.unpack_from("<q", content, offset + 6)[0]
        page_segments = content[offset + 26]
        header_end = offset + 27 + page_segments
        if header_end > len(content):
            break
        body_size = sum(content[offset + 27 : header_end])
        body_start = header_end
        body_end = min(len(content), body_start + body_size)
        if sample_rate == 0 and body_end - body_start >= 16:
            packet = content[body_start:body_end]
            if packet.startswith(b"OpusHead") and len(packet) >= 12:
                pre_skip = struct.unpack_from("<H", packet, 10)[0]
                sample_rate = 48000
            elif packet.startswith(b"\x01vorbis") and len(packet) >= 16:
                sample_rate = struct.unpack_from("<I", packet, 12)[0]
        if granule > max_granule:
            max_granule = granule
        if body_end <= offset:
            break
        offset = body_end
    if sample_rate > 0 and max_granule > pre_skip:
        return (max_granule - pre_skip) / float(sample_rate)
    return None


def _probe_mp4_duration(content: bytes) -> float | None:
    if len(content) < 8 or content[4:8] != b"ftyp":
        return None
    idx = content.find(b"mvhd")
    if idx < 4 or idx + 24 > len(content):
        return None
    version = content[idx + 4]
    if version == 0 and idx + 24 <= len(content):
        timescale, duration = struct.unpack_from(">II", content, idx + 16)
        return (duration / float(timescale)) if timescale > 0 and duration > 0 else None
    if version == 1 and idx + 36 <= len(content):
        timescale, duration = struct.unpack_from(">IQ", content, idx + 24)
        return (duration / float(timescale)) if timescale > 0 and duration > 0 else None
    return None


def _read_ebml_vint(data: bytes, offset: int, *, mask_first_bit: bool) -> tuple[int, int] | None:
    if offset >= len(data):
        return None
    first = data[offset]
    if first == 0:
        return None
    length = 1
    mask = 0x80
    while length <= 8 and not (first & mask):
        mask >>= 1
        length += 1
    if length > 8 or offset + length > len(data):
        return None
    value = first & (~mask if mask_first_bit else 0xFF)
    for idx in range(1, length):
        value = (value << 8) | data[offset + idx]
    return value, offset + length


def _probe_webm_duration(content: bytes) -> float | None:
    if not content.startswith(b"\x1a\x45\xdf\xa3"):
        return None
    timecode_scale = 1_000_000
    duration_units: float | None = None
    # Scan top-level Segment -> Info elements (bounded to header region).
    scan_limit = min(len(content), 65536)
    offset = 0
    while offset < scan_limit:
        elem_id_res = _read_ebml_vint(content, offset, mask_first_bit=False)
        if elem_id_res is None:
            break
        elem_id, pos = elem_id_res
        size_res = _read_ebml_vint(content, pos, mask_first_bit=True)
        if size_res is None:
            break
        elem_size, data_pos = size_res
        # Container elements we descend into: EBML (0x1A45DFA3), Segment (0x18538067), Info (0x1549A966)
        if elem_id in {0x1A45DFA3, 0x18538067, 0x1549A966}:
            offset = data_pos
            continue
        payload_end = min(len(content), data_pos + elem_size)
        if elem_id == 0x2AD7B1 and 1 <= elem_size <= 8 and payload_end == data_pos + elem_size:
            timecode_scale = int.from_bytes(content[data_pos:payload_end], "big")
        elif elem_id == 0x4489 and payload_end == data_pos + elem_size:
            if elem_size == 4:
                duration_units = struct.unpack_from(">f", content, data_pos)[0]
            elif elem_size == 8:
                duration_units = struct.unpack_from(">d", content, data_pos)[0]
            if duration_units is not None:
                break
        if payload_end <= offset:
            break
        offset = payload_end
    if duration_units is not None and math.isfinite(duration_units) and duration_units > 0 and timecode_scale > 0:
        return (duration_units * timecode_scale) / 1_000_000_000.0
    return None


def probe_audio_duration(content: bytes, *, max_duration_seconds: float | None = None) -> AudioProbeResult:
    """Inspect audio container metadata/packets and enforce max duration before transcription."""
    try:
        import av  # type: ignore[import-not-found]
    except ImportError:
        av = None

    if av is not None:
        return _probe_with_pyav(av, content, max_duration_seconds)

    duration_seconds = (
        _probe_wav_duration(content)
        or _probe_ogg_duration(content)
        or _probe_mp4_duration(content)
        or _probe_webm_duration(content)
    )
    _raise_if_duration_exceeded(duration_seconds, max_duration_seconds)
    return AudioProbeResult(duration_seconds=duration_seconds, container_format=None, has_audio_stream=True)
