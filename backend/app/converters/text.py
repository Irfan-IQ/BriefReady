"""Deterministic converters for direct pasted text, plain text (.txt), and Markdown (.md/.markdown)."""

from __future__ import annotations

import re
from time import perf_counter

from app.converters.base import BaseConverter
from app.converters.contracts import (
    ConversionResult,
    SourceSegment,
    SourceType,
    ValidatedInput,
)
from app.converters.text_decoding import decode_text_bytes

_ATX_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")


def build_text_segments(text: str) -> list[SourceSegment]:
    """Split normalized text/Markdown into paragraph/block segments with valid offsets."""
    segments: list[SourceSegment] = []
    current_heading: str | None = None
    fence_marker: str | None = None

    block_start: int | None = None
    block_end: int = 0
    cursor = 0
    paragraph_index = 0

    for line in text.splitlines(keepends=True):
        line_no_eol = line.rstrip("\r\n")
        line_len = len(line)
        content_end = cursor + len(line_no_eol)

        fence_match = _FENCE_RE.match(line_no_eol)
        if fence_match:
            marker_char = fence_match.group(1)[0]
            if fence_marker is None:
                fence_marker = marker_char
            elif fence_marker == marker_char and line_no_eol.strip() == fence_match.group(1):
                fence_marker = None

        if fence_marker is None and not line_no_eol.strip():
            if block_start is not None:
                seg_text = text[block_start:block_end]
                if seg_text.strip():
                    segments.append(
                        SourceSegment(
                            text=seg_text,
                            start_offset=block_start,
                            end_offset=block_end,
                            paragraph_index=paragraph_index,
                            section_heading=current_heading,
                        )
                    )
                    paragraph_index += 1
                block_start = None
        else:
            if fence_marker is None:
                heading_match = _ATX_HEADING_RE.match(line_no_eol)
                if heading_match:
                    current_heading = heading_match.group(2).strip()

            if block_start is None:
                block_start = cursor
            block_end = content_end

        cursor += line_len

    if block_start is not None:
        seg_text = text[block_start:block_end]
        if seg_text.strip():
            segments.append(
                SourceSegment(
                    text=seg_text,
                    start_offset=block_start,
                    end_offset=block_end,
                    paragraph_index=paragraph_index,
                    section_heading=current_heading,
                )
            )

    return segments


def _convert_text_or_markdown(validated_input: ValidatedInput, converter_name: str) -> ConversionResult:
    started = perf_counter()
    decoded = decode_text_bytes(validated_input.content)
    markdown = decoded.text
    segments = build_text_segments(markdown)
    elapsed = perf_counter() - started

    return ConversionResult(
        markdown=markdown,
        original_filename=validated_input.safe_filename,
        detected_mime_type=validated_input.mime_type,
        source_type=validated_input.source_type,
        converter_name=converter_name,
        character_count=len(markdown),
        conversion_duration_seconds=elapsed,
        warnings=decoded.warnings,
        segments=segments,
    )


class TextConverter(BaseConverter):
    """Converter for direct pasted text and plain text (.txt) files."""

    name = "text"
    supported_source_types = (SourceType.TEXT,)
    supported_extensions = (".txt",)
    supported_mime_types = ("text/plain",)

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        return _convert_text_or_markdown(validated_input, self.name)


class MarkdownConverter(BaseConverter):
    """Faithful converter for Markdown (.md, .markdown) files."""

    name = "markdown"
    supported_source_types = (SourceType.TEXT,)
    supported_extensions = (".md", ".markdown")
    supported_mime_types = ("text/markdown",)

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        return _convert_text_or_markdown(validated_input, self.name)
