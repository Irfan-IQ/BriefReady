"""Lazy, reusable faster-whisper adapter. PyAV decodes uploaded bytes in memory."""

from __future__ import annotations

from io import BytesIO
from threading import Lock
from typing import Any

from app.config import Settings, get_settings
from app.converters.errors import InvalidFileError, MissingDependencyError, ModelUnavailableError
from app.converters.transcription import Transcription, TranscriptSegment


class FasterWhisperProvider:
    _models: dict[tuple[str, str, str, str | None, bool], Any] = {}
    _init_lock = Lock()

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _get_model(self) -> Any:
        key = (
            self._settings.whisper_model,
            self._settings.whisper_device,
            self._settings.whisper_compute_type,
            self._settings.whisper_download_root,
            self._settings.whisper_local_files_only,
        )
        # A single lock also prevents two separately constructed providers from
        # downloading and loading the same model concurrently.
        with self._init_lock:
            if key not in self._models:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as exc:
                    raise MissingDependencyError(
                        "Audio transcription requires optional faster-whisper; install requirements-audio.txt"
                    ) from exc
                try:
                    self._models[key] = WhisperModel(
                        self._settings.whisper_model,
                        device=self._settings.whisper_device,
                        compute_type=self._settings.whisper_compute_type,
                        download_root=self._settings.whisper_download_root,
                        local_files_only=self._settings.whisper_local_files_only,
                    )
                except (OSError, RuntimeError, ValueError) as exc:
                    raise ModelUnavailableError(
                        "Whisper model could not be loaded; check model name, cache/download access, device and compute type"
                    ) from exc
            return self._models[key]

    def transcribe(self, audio: bytes, *, language: str | None = None) -> Transcription:
        model = self._get_model()
        try:
            try:
                with BytesIO(audio) as stream:
                    segments, info = model.transcribe(
                        stream,
                        language=language,
                        task="transcribe",
                        vad_filter=self._settings.whisper_vad_enabled,
                    )
                    # Exhaust inside the stream lifetime; inference is lazy.
                    items = _collect_segments(segments)
            except TypeError as exc:
                if "metadata_errors" not in str(exc):
                    raise
                decoded = _decode_audio_16k_mono(audio)
                segments, info = model.transcribe(
                    decoded,
                    language=language,
                    task="transcribe",
                    vad_filter=self._settings.whisper_vad_enabled,
                )
                items = _collect_segments(segments)
        except Exception as exc:
            # PyAV's FFmpegError derives directly from Exception; its subclasses
            # are raised for bad containers and unsupported codecs.
            if isinstance(exc, (OSError, ValueError, RuntimeError)) or type(exc).__module__.startswith("av."):
                raise InvalidFileError("Audio could not be decoded or its codec is unsupported") from exc
            raise
        return Transcription(
            segments=items,
            language=getattr(info, "language", None) or language,
            duration_seconds=getattr(info, "duration", None),
        )


def _collect_segments(segments: Any) -> tuple[TranscriptSegment, ...]:
    return tuple(
        TranscriptSegment(
            start_seconds=float(segment.start),
            end_seconds=float(segment.end),
            text=segment.text,
            avg_logprob=getattr(segment, "avg_logprob", None),
            no_speech_prob=getattr(segment, "no_speech_prob", None),
            compression_ratio=getattr(segment, "compression_ratio", None),
        )
        for segment in segments
    )


def _decode_audio_16k_mono(audio: bytes) -> Any:
    import av
    import numpy as np

    resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
    chunks: list[Any] = []
    with BytesIO(audio) as stream:
        with av.open(stream, mode="r") as container:
            audio_streams = list(getattr(container.streams, "audio", ()))
            if not audio_streams:
                raise InvalidFileError("Media container does not contain an audio stream")
            for frame in container.decode(audio_streams[0]):
                for resampled in resampler.resample(frame):
                    chunks.append(resampled.to_ndarray().reshape(-1))
            for resampled in resampler.resample(None):
                chunks.append(resampled.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32, copy=False)
