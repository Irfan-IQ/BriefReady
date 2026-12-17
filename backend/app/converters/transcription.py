"""Provider-neutral audio transcription contracts and deterministic test provider."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TranscriptSegment:
    start_seconds: float
    end_seconds: float
    text: str
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    compression_ratio: float | None = None


@dataclass(frozen=True)
class Transcription:
    segments: tuple[TranscriptSegment, ...]
    language: str | None = None
    duration_seconds: float | None = None


class TranscriptionProvider(Protocol):
    """Sync boundary that local or remote engines can implement.

    Call from a worker thread when used in an async server. The provider must
    return fully materialized segments, since faster-whisper yields lazily.
    """

    def transcribe(self, audio: bytes, *, language: str | None = None) -> Transcription: ...


class FakeTranscriptionProvider:
    """Deterministic provider for tests; never imports or downloads a model."""

    def __init__(self, result: Transcription) -> None:
        self.result = result
        self.calls: list[tuple[bytes, str | None]] = []

    def transcribe(self, audio: bytes, *, language: str | None = None) -> Transcription:
        self.calls.append((audio, language))
        return self.result
