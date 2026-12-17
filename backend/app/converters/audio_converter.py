"""Audio to timestamped Markdown using a replaceable transcription provider."""

from __future__ import annotations

import math
from time import perf_counter

from app.converters.base import BaseConverter
from app.converters.contracts import ConversionResult, ConversionWarning, SourceSegment, SourceType, ValidatedInput
from app.converters.errors import EmptyInputError, InvalidFileError
from app.converters.transcription import TranscriptionProvider, TranscriptSegment


def _timestamp(seconds: float) -> str:
    milliseconds = round(seconds * 1000)
    minutes, millis = divmod(milliseconds, 60_000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{millis // 1000:02d}.{millis % 1000:03d}"


def _quality_warnings(segment: TranscriptSegment, index: int) -> list[ConversionWarning]:
    # Whisper's indicators are heuristics, not calibrated correctness probabilities.
    reasons: list[str] = []
    if segment.avg_logprob is not None and segment.avg_logprob < -1.0:
        reasons.append("low average token log probability")
    if segment.compression_ratio is not None and segment.compression_ratio > 2.4:
        reasons.append("high text repetition/compression ratio")
    if segment.no_speech_prob is not None and segment.no_speech_prob > 0.6:
        reasons.append("high no-speech score")
    if not reasons:
        return []
    return [ConversionWarning(
        code="uncertain_transcription",
        message="Review this segment: " + ", ".join(reasons) + ". These are model heuristics, not correctness probabilities.",
        location=f"segment {index} ({_timestamp(segment.start_seconds)}–{_timestamp(segment.end_seconds)})",
    )]


class AudioConverter(BaseConverter):
    name = "audio"
    supported_source_types = (SourceType.AUDIO, SourceType.VOICE)
    supported_extensions = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm", ".aac")
    supported_mime_types = (
        "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/mp4",
        "audio/m4a", "audio/x-m4a", "audio/ogg", "audio/flac", "audio/webm", "audio/aac",
    )

    def __init__(self, provider: TranscriptionProvider | None = None, *, language: str | None = None) -> None:
        if provider is None:
            from app.converters.faster_whisper_provider import FasterWhisperProvider
            provider = FasterWhisperProvider()
        self.provider = provider
        self.language = language

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        return self.convert_with_language(validated_input, language=self.language)

    def convert_with_language(self, validated_input: ValidatedInput, *, language: str | None = None) -> ConversionResult:
        """Override language per request; None asks the provider to auto-detect."""
        started = perf_counter()
        transcription = self.provider.transcribe(validated_input.content, language=language)
        ordered = sorted(enumerate(transcription.segments), key=lambda pair: (pair[1].start_seconds, pair[0]))
        warnings: list[ConversionWarning] = []
        if [index for index, _ in ordered] != list(range(len(ordered))):
            warnings.append(ConversionWarning(code="segments_reordered", message="Transcription segments were reordered by start time."))
        chunks: list[str] = []
        segments: list[SourceSegment] = []
        cursor = 0
        for index, (_, segment) in enumerate(ordered, start=1):
            if not all(math.isfinite(value) for value in (segment.start_seconds, segment.end_seconds)) or segment.start_seconds < 0 or segment.end_seconds < segment.start_seconds:
                raise InvalidFileError("Transcription returned invalid segment timestamps")
            text = " ".join(segment.text.split())
            if not text:
                continue
            prefix = f"[{_timestamp(segment.start_seconds)}–{_timestamp(segment.end_seconds)}] "
            line = prefix + text
            if chunks:
                cursor += 2
            chunks.append(line)
            segments.append(SourceSegment(
                text=text,
                start_offset=cursor + len(prefix),
                end_offset=cursor + len(line),
                audio_start_seconds=segment.start_seconds,
                audio_end_seconds=segment.end_seconds,
            ))
            cursor += len(line)
            warnings.extend(_quality_warnings(segment, index))
        if not chunks:
            raise EmptyInputError("Audio contains no transcribed speech; it may be silent or only noise")
        markdown = "\n\n".join(chunks)
        return ConversionResult(
            markdown=markdown,
            original_filename=validated_input.safe_filename,
            detected_mime_type=validated_input.mime_type,
            source_type=validated_input.source_type,
            converter_name=self.name,
            character_count=len(markdown),
            conversion_duration_seconds=perf_counter() - started,
            audio_duration_seconds=transcription.duration_seconds,
            detected_language=transcription.language or language,
            warnings=warnings,
            segments=segments,
        )
