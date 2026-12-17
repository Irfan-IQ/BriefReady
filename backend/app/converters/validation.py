"""Shared input validation, filename sanitization, size bounds, and format verification."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.config import Settings, get_settings
from app.converters.contracts import SourceType, ValidatedInput
from app.converters.errors import (
    EmptyInputError,
    FileSizeLimitError,
    InvalidFileError,
    UnsupportedFormatError,
)
from app.converters.text_decoding import decode_text_bytes


@dataclass(frozen=True)
class _FormatSpec:
    mime_type: str
    source_type: SourceType


_EXTENSION_MAP: dict[str, _FormatSpec] = {
    ".txt": _FormatSpec("text/plain", SourceType.TEXT),
    ".md": _FormatSpec("text/markdown", SourceType.TEXT),
    ".markdown": _FormatSpec("text/markdown", SourceType.TEXT),
    ".csv": _FormatSpec("text/csv", SourceType.TEXT),
    ".pdf": _FormatSpec("application/pdf", SourceType.DOCUMENT),
    ".docx": _FormatSpec(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        SourceType.DOCUMENT,
    ),
    ".doc": _FormatSpec("application/msword", SourceType.DOCUMENT),
    ".mp3": _FormatSpec("audio/mpeg", SourceType.AUDIO),
    ".wav": _FormatSpec("audio/wav", SourceType.AUDIO),
    ".m4a": _FormatSpec("audio/mp4", SourceType.AUDIO),
    ".ogg": _FormatSpec("audio/ogg", SourceType.AUDIO),
    ".flac": _FormatSpec("audio/flac", SourceType.AUDIO),
    ".webm": _FormatSpec("audio/webm", SourceType.AUDIO),
    ".aac": _FormatSpec("audio/aac", SourceType.AUDIO),
}

_MIME_TO_SOURCE_TYPE: dict[str, SourceType] = {
    "text/plain": SourceType.TEXT,
    "text/markdown": SourceType.TEXT,
    "text/csv": SourceType.TEXT,
    "application/pdf": SourceType.DOCUMENT,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": SourceType.DOCUMENT,
    "application/msword": SourceType.DOCUMENT,
    "audio/mpeg": SourceType.AUDIO,
    "audio/mp3": SourceType.AUDIO,
    "audio/wav": SourceType.AUDIO,
    "audio/x-wav": SourceType.AUDIO,
    "audio/wave": SourceType.AUDIO,
    "audio/x-pn-wav": SourceType.AUDIO,
    "audio/mp4": SourceType.AUDIO,
    "audio/m4a": SourceType.AUDIO,
    "audio/x-m4a": SourceType.AUDIO,
    "audio/ogg": SourceType.AUDIO,
    "audio/opus": SourceType.AUDIO,
    "audio/flac": SourceType.AUDIO,
    "audio/webm": SourceType.AUDIO,
    "audio/aac": SourceType.AUDIO,
}

_UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


def sanitize_filename(filename: str | None, *, max_length: int = 255) -> str | None:
    """Return a safe basename without path traversal or control characters."""
    if filename is None:
        return None
    stripped = filename.strip()
    if not stripped:
        return None
    if "\x00" in stripped:
        raise InvalidFileError("Filename contains null bytes")

    # Normalize separators and take only the final path component.
    basename = stripped.replace("\\", "/").split("/")[-1].strip()
    if basename in {"", ".", ".."}:
        raise InvalidFileError("Filename is not a valid file name")

    cleaned = _UNSAFE_FILENAME_CHARS.sub("_", basename).strip(". ")
    if not cleaned or cleaned in {".", ".."}:
        raise InvalidFileError("Filename is not a valid file name")

    if len(cleaned) <= max_length:
        return cleaned

    dot_idx = cleaned.rfind(".")
    if 0 < dot_idx < len(cleaned) - 1:
        ext = cleaned[dot_idx:]
        stem_budget = max(1, max_length - len(ext))
        return f"{cleaned[:stem_budget]}{ext}"[:max_length]
    return cleaned[:max_length]


def extract_extension(filename: str | None) -> str:
    """Extract normalized lowercase file extension including leading dot."""
    if not filename:
        return ""
    dot_idx = filename.rfind(".")
    if dot_idx <= 0 or dot_idx == len(filename) - 1:
        return ""
    return filename[dot_idx:].lower()


def _normalize_mime_type(declared_mime_type: str | None) -> str | None:
    if not declared_mime_type:
        return None
    base = declared_mime_type.split(";")[0].strip().lower()
    return base or None


def _sniff_audio_mime(content: bytes) -> str | None:
    """Detect actual audio container MIME type from leading magic bytes."""
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WAVE":
        return "audio/wav"
    if content.startswith(b"OggS"):
        return "audio/ogg"
    if content.startswith(b"fLaC"):
        return "audio/flac"
    if content.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    if len(content) >= 8 and content[4:8] == b"ftyp":
        return "audio/mp4"
    if content.startswith(b"ID3"):
        return "audio/mpeg"
    if content.startswith(b"ADIF"):
        return "audio/aac"
    if len(content) >= 2 and content[0] == 0xFF and (content[1] & 0xE0) == 0xE0:
        return "audio/aac" if (content[1] & 0x06) == 0 else "audio/mpeg"
    return None


def _verify_magic_bytes(content: bytes, extension: str, mime_type: str) -> None:
    """Verify basic file signatures so obviously corrupt/mismatched files fail early."""
    if extension == ".pdf" or mime_type == "application/pdf":
        if not content[:1024].lstrip().startswith(b"%PDF-"):
            raise InvalidFileError("File does not have a valid PDF header")
        return

    if extension == ".docx" or mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        if not (content.startswith(b"PK\x03\x04") or content.startswith(b"PK\x05\x06")):
            raise InvalidFileError("File does not have a valid DOCX archive header")
        return

    if extension == ".doc" or mime_type == "application/msword":
        if not content.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            raise InvalidFileError("File does not have a valid legacy DOC container signature")
        return

    if extension == ".wav" or mime_type in {"audio/wav", "audio/x-wav"}:
        if len(content) < 12 or content[:4] != b"RIFF" or content[8:12] != b"WAVE":
            raise InvalidFileError("File does not have a valid WAV header")
        return

    if extension == ".ogg" or mime_type == "audio/ogg":
        if not content.startswith(b"OggS"):
            raise InvalidFileError("File does not have a valid OGG header")
        return

    if extension == ".flac" or mime_type == "audio/flac":
        if not content.startswith(b"fLaC"):
            raise InvalidFileError("File does not have a valid FLAC header")
        return

    if extension == ".webm" or mime_type == "audio/webm":
        if not content.startswith(b"\x1a\x45\xdf\xa3"):
            raise InvalidFileError("File does not have a valid WebM header")
        return

    if extension == ".mp3" or mime_type in {"audio/mpeg", "audio/mp3"}:
        has_id3 = content.startswith(b"ID3")
        has_sync = len(content) >= 2 and content[0] == 0xFF and (content[1] & 0xE0) == 0xE0
        if not (has_id3 or has_sync):
            raise InvalidFileError("File does not have a valid MP3 header")
        return

    if extension == ".m4a" or mime_type in {"audio/mp4", "audio/m4a", "audio/x-m4a"}:
        if len(content) < 8 or content[4:8] != b"ftyp":
            raise InvalidFileError("File does not have a valid M4A/MP4 header")
        return

    if extension in {".txt", ".md", ".markdown", ".csv"} or mime_type.startswith("text/"):
        decode_text_bytes(content)


def _size_limit_for_source_type(source_type: SourceType, settings: Settings) -> int:
    if source_type == SourceType.TEXT:
        return settings.conversion_max_text_bytes
    if source_type in {SourceType.AUDIO, SourceType.VOICE}:
        return settings.conversion_max_audio_bytes
    return settings.conversion_max_file_bytes


def validate_input(
    content: bytes,
    *,
    filename: str | None = None,
    declared_mime_type: str | None = None,
    source_type_hint: SourceType | None = None,
    settings: Settings | None = None,
    max_bytes_override: int | None = None,
) -> ValidatedInput:
    """Validate raw input bytes, filename, size bounds, and format signature."""
    if not content:
        raise EmptyInputError("Input payload is empty")

    cfg = settings or get_settings()
    safe_name = sanitize_filename(filename, max_length=cfg.conversion_max_filename_length)
    extension = extract_extension(safe_name)
    normalized_declared_mime = _normalize_mime_type(declared_mime_type)

    spec = _EXTENSION_MAP.get(extension)
    if spec is not None:
        detected_mime = spec.mime_type
        detected_source_type = spec.source_type
    elif normalized_declared_mime and normalized_declared_mime in _MIME_TO_SOURCE_TYPE:
        detected_mime = normalized_declared_mime
        detected_source_type = _MIME_TO_SOURCE_TYPE[normalized_declared_mime]
    elif source_type_hint == SourceType.TEXT and not extension and not normalized_declared_mime:
        detected_mime = "text/plain"
        detected_source_type = SourceType.TEXT
    elif source_type_hint in {SourceType.AUDIO, SourceType.VOICE} and (
        not normalized_declared_mime or normalized_declared_mime in {"application/octet-stream", "video/webm"}
    ):
        sniffed_mime = _sniff_audio_mime(content)
        if sniffed_mime is None:
            raise InvalidFileError("Audio payload does not match any supported audio container format")
        detected_mime = sniffed_mime
        detected_source_type = source_type_hint
    else:
        raise UnsupportedFormatError(
            f"Unsupported input format: {safe_name or normalized_declared_mime or 'unknown'}"
        )

    if source_type_hint == SourceType.VOICE and detected_source_type == SourceType.AUDIO:
        detected_source_type = SourceType.VOICE
    elif source_type_hint is not None and source_type_hint != detected_source_type:
        raise InvalidFileError(
            f"Source type hint '{source_type_hint.value}' does not match the detected format"
        )

    if (
        spec is not None
        and normalized_declared_mime
        and normalized_declared_mime != "application/octet-stream"
        and normalized_declared_mime in _MIME_TO_SOURCE_TYPE
        and _MIME_TO_SOURCE_TYPE[normalized_declared_mime] != spec.source_type
    ):
        raise InvalidFileError(
            f"Declared MIME type '{normalized_declared_mime}' does not match extension '{extension}'"
        )

    byte_size = len(content)
    limit = max_bytes_override if max_bytes_override is not None else _size_limit_for_source_type(detected_source_type, cfg)
    if byte_size > limit:
        raise FileSizeLimitError(
            f"Input size ({byte_size} bytes) exceeds maximum allowed limit ({limit} bytes)",
            details={"byte_size": byte_size, "max_bytes": limit},
        )

    if detected_source_type in {SourceType.AUDIO, SourceType.VOICE}:
        sniffed_mime = _sniff_audio_mime(content)
        if sniffed_mime is None:
            raise InvalidFileError(f"File does not have a valid audio container header ({detected_mime})")
        detected_mime = sniffed_mime
    else:
        _verify_magic_bytes(content, extension, detected_mime)

    return ValidatedInput(
        content=content,
        filename=filename,
        safe_filename=safe_name,
        extension=extension,
        mime_type=detected_mime,
        source_type=detected_source_type,
        byte_size=byte_size,
    )
