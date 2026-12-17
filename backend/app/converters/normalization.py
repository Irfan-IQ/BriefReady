"""Deterministic Markdown normalization that preserves segment offsets."""

from __future__ import annotations

from typing import Sequence

from app.converters.contracts import ConversionResult, SourceSegment
from app.converters.errors import EmptyInputError


def normalize_markdown_with_map(markdown: str) -> tuple[str, list[int]]:
    """Normalize line endings and excessive blank lines while tracking index mapping.

    Preserves all wording, numbers, currencies, negations, dates, qualifiers,
    headings, lists, and tables. Returns `(normalized_markdown, index_map)` where
    `index_map[i]` is the corresponding character offset in `normalized_markdown`
    for original offset `i` in `0..len(markdown)`.
    """
    length = len(markdown)
    out_chars: list[str] = []
    step1_map: list[int] = [0] * (length + 1)
    consecutive_newlines = 0

    for idx, ch in enumerate(markdown):
        step1_map[idx] = len(out_chars)
        if ch == "\r":
            if idx + 1 < length and markdown[idx + 1] == "\n":
                continue
            if consecutive_newlines < 2:
                out_chars.append("\n")
                consecutive_newlines += 1
        elif ch == "\n":
            if consecutive_newlines < 2:
                out_chars.append("\n")
                consecutive_newlines += 1
        elif ord(ch) == 0x7F or (ord(ch) < 0x20 and ch != "\t"):
            continue
        else:
            consecutive_newlines = 0
            out_chars.append(ch)

    step1_map[length] = len(out_chars)
    step1_str = "".join(out_chars)

    leading_ws = len(step1_str) - len(step1_str.lstrip())
    trailing_end = len(step1_str.rstrip())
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
        orig_start = min(max(seg.start_offset, 0), max_orig)
        orig_end = min(max(seg.end_offset, 0), max_orig)
        new_start = index_map[orig_start]
        new_end = index_map[orig_end]
        if new_end <= new_start:
            continue
        remapped.append(
            seg.model_copy(
                update={
                    "start_offset": new_start,
                    "end_offset": new_end,
                }
            )
        )
    # Ensure all segments stay strictly within final markdown bounds.
    md_len = len(normalized_markdown)
    return [seg for seg in remapped if 0 <= seg.start_offset < seg.end_offset <= md_len]


def normalize_conversion_result(result: ConversionResult) -> ConversionResult:
    """Normalize a `ConversionResult` in-place style, returning a validated copy."""
    normalized_md, index_map = normalize_markdown_with_map(result.markdown)
    if not normalized_md:
        raise EmptyInputError("Converted Markdown output is empty after normalization")

    remapped_segments = normalize_segments(result.segments, index_map, normalized_md)
    return result.model_copy(
        update={
            "markdown": normalized_md,
            "character_count": len(normalized_md),
            "segments": remapped_segments,
        }
    )
