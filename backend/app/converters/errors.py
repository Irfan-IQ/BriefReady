"""Typed exceptions for the independent multimodal input conversion subsystem."""

from __future__ import annotations

from typing import Any


class ConversionError(Exception):
    """Base error for all input validation and conversion failures."""

    code: str = "conversion_error"
    http_status: int = 500

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        http_status: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if http_status is not None:
            self.http_status = http_status
        self.details = details or {}


class UnsupportedFormatError(ConversionError):
    """Raised when an input format or MIME type has no registered converter."""

    code = "unsupported_format"
    http_status = 415


class InvalidFileError(ConversionError):
    """Raised when an input file is corrupt, malformed, or mismatches its format."""

    code = "invalid_file"
    http_status = 422


class EmptyInputError(ConversionError):
    """Raised when the input payload or extracted content is empty."""

    code = "empty_input"
    http_status = 422


class FileSizeLimitError(ConversionError):
    """Raised when an input payload exceeds configured size limits."""

    code = "file_too_large"
    http_status = 413


class AudioDurationLimitError(ConversionError):
    """Raised when decoded audio duration exceeds configured limits."""

    code = "audio_duration_limit_exceeded"
    http_status = 413


class TranscriptionOverloadError(ConversionError):
    """Raised when concurrent transcription capacity is saturated."""

    code = "transcription_overloaded"
    http_status = 503


class MissingDependencyError(ConversionError):
    """Raised when an optional converter dependency is not installed."""

    code = "missing_dependency"
    http_status = 503


class ModelUnavailableError(ConversionError):
    """Raised when the configured transcription model cannot be loaded."""

    code = "model_unavailable"
    http_status = 503


class ConversionTimeoutError(ConversionError):
    """Raised when a conversion exceeds its configured time budget."""

    code = "conversion_timeout"
    http_status = 504


class ConversionFailedError(ConversionError):
    """Raised when a converter fails unexpectedly during extraction."""

    code = "conversion_failed"
    http_status = 500
