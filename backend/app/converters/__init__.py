"""Independent multimodal input conversion subsystem."""

from app.converters.base import BaseConverter
from app.converters.audio_converter import AudioConverter
from app.converters.audio_probe import AudioProbeResult, probe_audio_duration
from app.converters.faster_whisper_provider import FasterWhisperProvider
from app.converters.transcription import FakeTranscriptionProvider, Transcription, TranscriptionProvider, TranscriptSegment
from app.converters.contracts import (
    ConversionResult,
    ConversionWarning,
    SourceMetadata,
    SourceSegment,
    SourceType,
    ValidatedInput,
)
from app.converters.csv_converter import CsvConverter
from app.converters.docx_converter import DocxConverter, LegacyDocConverter
from app.converters.pdf_converter import PdfConverter
from app.converters.errors import (
    AudioDurationLimitError,
    ConversionError,
    ConversionFailedError,
    ConversionTimeoutError,
    EmptyInputError,
    FileSizeLimitError,
    InvalidFileError,
    MissingDependencyError,
    ModelUnavailableError,
    TranscriptionOverloadError,
    UnsupportedFormatError,
)
from app.converters.normalization import (
    normalize_conversion_result,
    normalize_markdown_with_map,
    normalize_segments,
)
from app.converters.registry import (
    ConverterRegistry,
    create_default_registry,
    register_default_converters,
)
from app.converters.service import ConversionService
from app.converters.text import MarkdownConverter, TextConverter
from app.converters.text_decoding import DecodedText, decode_text_bytes
from app.converters.validation import extract_extension, sanitize_filename, validate_input

__all__ = [
    "BaseConverter",
    "AudioConverter",
    "AudioDurationLimitError",
    "AudioProbeResult",
    "FasterWhisperProvider",
    "FakeTranscriptionProvider",
    "Transcription",
    "TranscriptionOverloadError",
    "TranscriptionProvider",
    "TranscriptSegment",
    "ConversionError",
    "ConversionFailedError",
    "ConversionResult",
    "ConversionService",
    "ConversionTimeoutError",
    "ConversionWarning",
    "ConverterRegistry",
    "CsvConverter",
    "DocxConverter",
    "LegacyDocConverter",
    "PdfConverter",
    "DecodedText",
    "EmptyInputError",
    "FileSizeLimitError",
    "InvalidFileError",
    "MarkdownConverter",
    "MissingDependencyError",
    "ModelUnavailableError",
    "SourceMetadata",
    "SourceSegment",
    "SourceType",
    "TextConverter",
    "UnsupportedFormatError",
    "ValidatedInput",
    "create_default_registry",
    "decode_text_bytes",
    "extract_extension",
    "normalize_conversion_result",
    "normalize_markdown_with_map",
    "normalize_segments",
    "probe_audio_duration",
    "register_default_converters",
    "sanitize_filename",
    "validate_input",
]
