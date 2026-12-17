"""Shared text decoding, binary detection, and control-character sanitization."""

from __future__ import annotations

from dataclasses import dataclass

import charset_normalizer

from app.converters.contracts import ConversionWarning
from app.converters.errors import EmptyInputError, InvalidFileError

_BINARY_MAGIC_PREFIXES: tuple[bytes, ...] = (
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"\x7fELF",
    b"\x1f\x8b\x08",
    b"BZh",
    b"\x1a\x45\xdf\xa3",
    b"OggS",
    b"fLaC",
)

_MAX_FALLBACK_CHAOS = 0.2
_MAX_CONTROL_CHAR_RATIO = 0.10


@dataclass(frozen=True)
class DecodedText:
    """Result of decoding and sanitizing raw text bytes."""

    text: str
    encoding: str
    warnings: list[ConversionWarning]


def _has_binary_magic(content: bytes) -> bool:
    if any(content.startswith(prefix) for prefix in _BINARY_MAGIC_PREFIXES):
        return True
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] in {b"WAVE", b"AVI "}:
        return True
    if content[:1024].lstrip().startswith(b"%PDF-"):
        return True
    return False


def _is_invalid_control_char(ch: str) -> bool:
    code = ord(ch)
    if code == 0x7F:
        return True
    return code < 0x20 and ch not in ("\t", "\n", "\r")


def _try_decode_bomless_utf16(content: bytes) -> tuple[str, str] | None:
    """Attempt to decode BOM-less UTF-16 LE/BE when null bytes appear strictly in one lane."""
    if len(content) < 2 or len(content) % 2 != 0:
        return None

    even_nulls = sum(1 for b in content[0::2] if b == 0)
    odd_nulls = sum(1 for b in content[1::2] if b == 0)

    if odd_nulls > 0 and even_nulls == 0:
        candidate_encoding = "utf-16-le"
    elif even_nulls > 0 and odd_nulls == 0:
        candidate_encoding = "utf-16-be"
    else:
        return None

    try:
        decoded = content.decode(candidate_encoding, errors="strict")
    except UnicodeDecodeError:
        return None

    if "\x00" in decoded:
        return None
    return decoded, candidate_encoding


def _decode_raw_bytes(content: bytes) -> tuple[str, str, list[ConversionWarning]]:
    """Decode bytes using UTF-8, UTF-8 BOM, UTF-16, or controlled charset-normalizer fallback."""
    if _has_binary_magic(content):
        raise InvalidFileError("Binary file masquerading as text input")

    warnings: list[ConversionWarning] = []

    # 1. UTF-8 with BOM
    if content.startswith(b"\xef\xbb\xbf"):
        if b"\x00" in content:
            raise InvalidFileError("Text input contains binary null bytes")
        try:
            return content.decode("utf-8-sig", errors="strict"), "utf-8-sig", warnings
        except UnicodeDecodeError as exc:
            raise InvalidFileError("Text input with UTF-8 BOM contains invalid UTF-8 bytes") from exc

    # 2. UTF-16 with BOM (exclude UTF-32 LE prefix \xff\xfe\x00\x00)
    if (content.startswith(b"\xff\xfe") and not content.startswith(b"\xff\xfe\x00\x00")) or content.startswith(
        b"\xfe\xff"
    ):
        if len(content) % 2 != 0:
            raise InvalidFileError("UTF-16 text input has an odd byte length")
        try:
            decoded = content.decode("utf-16", errors="strict")
        except UnicodeDecodeError as exc:
            raise InvalidFileError("Text input with UTF-16 BOM contains invalid UTF-16 bytes") from exc
        if "\x00" in decoded:
            raise InvalidFileError("Text input contains binary null bytes")
        return decoded, "utf-16", warnings

    # 3. BOM-less UTF-16 heuristic when null bytes are present
    if b"\x00" in content:
        utf16_result = _try_decode_bomless_utf16(content)
        if utf16_result is not None:
            decoded, enc = utf16_result
            return decoded, enc, warnings
        raise InvalidFileError("Text input contains binary null bytes")

    # 4. Standard UTF-8
    try:
        return content.decode("utf-8", errors="strict"), "utf-8", warnings
    except UnicodeDecodeError:
        pass

    # 5. Controlled charset-normalizer fallback
    match = charset_normalizer.from_bytes(content).best()
    if match is None or match.chaos > _MAX_FALLBACK_CHAOS:
        raise InvalidFileError(
            "Unable to reliably decode text input; unsupported encoding or binary content"
        )

    try:
        decoded = content.decode(match.encoding, errors="strict")
    except (UnicodeDecodeError, LookupError) as exc:
        raise InvalidFileError(
            f"Unable to decode text input cleanly with detected encoding '{match.encoding}'"
        ) from exc

    warnings.append(
        ConversionWarning(
            code="fallback_encoding",
            message=f"Decoded text using fallback encoding '{match.encoding}'",
            severity="warning" if match.chaos > 0 else "info",
        )
    )
    return decoded, match.encoding, warnings


def decode_text_bytes(content: bytes) -> DecodedText:
    """Decode text bytes, reject binary/undecodable inputs, and strip invalid control characters."""
    if not content:
        raise EmptyInputError("Text input is empty")

    raw_text, encoding, warnings = _decode_raw_bytes(content)

    # Strip stray leading BOM if any.
    if raw_text.startswith("\ufeff"):
        raw_text = raw_text.lstrip("\ufeff")

    # Check and strip invalid control characters while preserving \t, \n, \r.
    control_count = sum(1 for ch in raw_text if _is_invalid_control_char(ch))
    if raw_text and (control_count / len(raw_text)) > _MAX_CONTROL_CHAR_RATIO:
        raise InvalidFileError("Input contains excessive control characters and appears to be binary")

    if control_count > 0:
        cleaned = "".join(ch for ch in raw_text if not _is_invalid_control_char(ch))
        warnings.append(
            ConversionWarning(
                code="control_characters_removed",
                message=f"Removed {control_count} invalid control character(s)",
                severity="info",
            )
        )
    else:
        cleaned = raw_text

    normalized_lines = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized_lines.strip():
        raise EmptyInputError("Text input is empty")

    return DecodedText(text=normalized_lines, encoding=encoding, warnings=warnings)
