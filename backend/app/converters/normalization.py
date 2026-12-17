"""Deterministic Markdown normalization that preserves segment offsets."""

from __future__ import annotations

from typing import Sequence

from app.converters.contracts import ConversionResult, SourceSegment
from app.converters.errors import EmptyInputError, InvalidFileError


def normalize_markdown_with_map(markdown: str) -> tuple[str, list[int]]:
    """Normalize line endings conservatively while tracking index mapping.

    Preserves Markdown indentation and whitespace inside code blocks. Only
    document framing blank lines and runs of more than two blank lines outside
    code blocks are normalized. Returns `(normalized_markdown, index_map)` where
    `index_map[i]` is the corresponding character offset in `normalized_markdown`
    for original offset `i` in `0..len(markdown)`.
    """
    length = len(markdown)
    out_chars: list[str] = []
    step1_map: list[int] = [0] * (length + 1)
    consecutive_newlines = 0
    fence_char: str | None = None
    line_has_content = False
    blank_lines_outside_code = 0

    for idx, ch in enumerate(markdown):
        step1_map[idx] = len(out_chars)
        if ch == "\r":
            if idx + 1 < length and markdown[idx + 1] == "\n":
                continue
            ch = "\n"
        if ch == "\n":
            if not line_has_content and fence_char is None:
                blank_lines_outside_code += 1
                # Keep at most one empty line between Markdown blocks. This
                # does not affect blank lines in fenced or indented code.
                if blank_lines_outside_code > 2:
                    step1_map[idx] = len(out_chars)
                    continue
            else:
                blank_lines_outside_code = 0
            out_chars.append("\n")
            consecutive_newlines += 1
            line_has_content = False
            continue
        elif ord(ch) == 0x7F or (ord(ch) < 0x20 and ch != "\t"):
            continue
        else:
            consecutive_newlines = 0
            out_chars.append(ch)
            if ch not in " \t":
                line_has_content = True
            # Track only simple fenced blocks; indentation is deliberately
            # untouched and therefore remains safe for indented code blocks.
            if ch in "`~" and len(out_chars) >= 3:
                recent = "".join(out_chars[-3:])
                if recent == ch * 3:
                    fence_char = None if fence_char == ch else ch

    step1_map[length] = len(out_chars)
    step1_str = "".join(out_chars)

    # Remove only blank lines framing the document; never strip indentation
    # from the first or last non-empty Markdown line.
    leading_ws = 0
    while leading_ws < len(step1_str) and step1_str[leading_ws] == "\n":
        leading_ws += 1
    trailing_end = len(step1_str)
    while trailing_end > leading_ws and step1_str[trailing_end - 1] == "\n":
        trailing_end -= 1
    if trailing_end <= leading_ws:
        return "", [0] * (length + 1)

    normalized = step1_str[leading_ws:trailing_end]
    norm_len = len(normalized)
    final_map = [min(max(pos - leading_ws, 0), norm_len) for pos in step1_map]
    return normalized, final_map


def normalize_segments(
    segments: Sequence[SourceSegment],
    index_map: Sequence[int],
    normalized_markdown: str,
) -> list[SourceSegment]:
    """Remap segment character offsets to refer to `normalized_markdown`."""
    remapped: list[SourceSegment] = []
    max_orig = len(index_map) - 1
    for seg in segments:
        if not (0 <= seg.start_offset < seg.end_offset <= max_orig):
            raise InvalidFileError("Converter returned a source segment outside its Markdown input")
        orig_start = seg.start_offset
        orig_end = seg.end_offset
        new_start = index_map[orig_start]
        new_end = index_map[orig_end]
        if new_end <= new_start:
            raise InvalidFileError("Converter returned an empty source segment after normalization")
        segment_text = normalized_markdown[new_start:new_end]
        remapped.append(
            seg.model_copy(
                update={
                    "start_offset": new_start,
                    "end_offset": new_end,
                    "text": segment_text,
                }
            )
        )
    # Ensure all segments stay strictly within final markdown bounds.
    md_len = len(normalized_markdown)
    if any(not (0 <= seg.start_offset < seg.end_offset <= md_len) for seg in remapped):
        raise InvalidFileError("Converter returned a source segment outside normalized Markdown")
    return remapped


def normalize_conversion_result(result: ConversionResult) -> ConversionResult:
    """Normalize a `ConversionResult` in-place style, returning a validated copy."""
    normalized_md, index_map = normalize_markdown_with_map(result.markdown)
    if not normalized_md:
        raise EmptyInputError("Converted Markdown output is empty after normalization")

    remapped_segments = normalize_segments(result.segments, index_map, normalized_md)
    normalized = result.model_copy(
        update={
            "markdown": normalized_md,
            "character_count": len(normalized_md),
            "segments": remapped_segments,
        }
    )
    # model_copy(update=...) intentionally skips validators in Pydantic v2.
    return ConversionResult.model_validate(normalized.model_dump())
