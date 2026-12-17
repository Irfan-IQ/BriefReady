"""Deterministic CSV-to-Markdown-table converter using Python's csv module."""

from __future__ import annotations

import csv
import io
from time import perf_counter

from app.converters.base import BaseConverter
from app.converters.contracts import (
    ConversionResult,
    ConversionWarning,
    SourceSegment,
    SourceType,
    ValidatedInput,
)
from app.converters.errors import EmptyInputError, InvalidFileError
from app.converters.text_decoding import decode_text_bytes


def _escape_markdown_cell(value: str) -> str:
    """Escape Markdown table delimiters and preserve multiline cells via `<br>`."""
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    return normalized.replace("|", "\\|").replace("\n", "<br>")


def _format_markdown_row(cells: list[str]) -> str:
    escaped = [_escape_markdown_cell(cell) for cell in cells]
    return f"| {' | '.join(escaped)} |"


class CsvConverter(BaseConverter):
    """Converter for CSV (.csv) files into GitHub-Flavored Markdown tables."""

    name = "csv"
    supported_source_types = (SourceType.TEXT,)
    supported_extensions = (".csv",)
    supported_mime_types = ("text/csv",)

    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        started = perf_counter()
        decoded = decode_text_bytes(validated_input.content)
        warnings: list[ConversionWarning] = list(decoded.warnings)

        reader = csv.reader(
            io.StringIO(decoded.text, newline=""),
            delimiter=",",
            quotechar='"',
            strict=True,
        )
        try:
            raw_rows = list(reader)
        except csv.Error as exc:
            raise InvalidFileError(f"Malformed CSV input: {exc}") from exc

        rows = [row for row in raw_rows if row]
        if not rows:
            raise EmptyInputError("CSV input contains no rows")
        if all(all(not cell.strip() for cell in row) for row in rows):
            raise EmptyInputError("CSV input contains no data")

        header_len = len(rows[0])
        max_cols = max(len(row) for row in rows)
        if any(len(row) != header_len for row in rows[1:]):
            warnings.append(
                ConversionWarning(
                    code="inconsistent_csv_columns",
                    message="CSV rows have inconsistent column counts; padded missing cells",
                    severity="warning",
                )
            )

        padded_rows = [row + [""] * (max_cols - len(row)) for row in rows]
        header_line = _format_markdown_row(padded_rows[0])
        separator_line = f"| {' | '.join('---' for _ in range(max_cols))} |"
        data_lines = [_format_markdown_row(row) for row in padded_rows[1:]]

        all_lines = [header_line, separator_line, *data_lines]
        markdown = "\n".join(all_lines)

        segments: list[SourceSegment] = []
        cursor = 0
        # Header row as segment 0, then each data row as subsequent segments.
        for line_idx, line in enumerate(all_lines):
            end = cursor + len(line)
            if line_idx != 1:  # Skip separator row from content segments.
                segments.append(
                    SourceSegment(
                        text=line,
                        start_offset=cursor,
                        end_offset=end,
                        paragraph_index=len(segments),
                    )
                )
            cursor = end + 1  # +1 for '\n'

        elapsed = perf_counter() - started
        return ConversionResult(
            markdown=markdown,
            original_filename=validated_input.safe_filename,
            detected_mime_type=validated_input.mime_type,
            source_type=validated_input.source_type,
            converter_name=self.name,
            character_count=len(markdown),
            conversion_duration_seconds=elapsed,
            warnings=warnings,
            segments=segments,
        )
