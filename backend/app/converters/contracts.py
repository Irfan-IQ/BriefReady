"""Pydantic contracts for the independent multimodal input conversion subsystem."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SourceType(StrEnum):
    """High-level input modality."""

    TEXT = "text"
    DOCUMENT = "document"
    AUDIO = "audio"
    VOICE = "voice"


class ConversionWarning(BaseModel):
    """Explicit warning emitted when extraction is partial, lossy, or uncertain."""

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    severity: Literal["info", "warning"] = "warning"
    location: str | None = None


class SourceMetadata(BaseModel):
    """Metadata describing the converted source input."""

    original_filename: str | None = None
    detected_mime_type: str = Field(min_length=1)
    source_type: SourceType
    converter_name: str = Field(min_length=1)
    byte_size: int = Field(ge=0)
    page_count: int | None = Field(default=None, ge=0)
    audio_duration_seconds: float | None = Field(default=None, ge=0)
    detected_language: str | None = None


class SourceSegment(BaseModel):
    """A traceable segment mapped with Python Unicode code-point offsets.

    Offsets are zero-based, inclusive at the start and exclusive at the end.
    JavaScript consumers must account for the difference between Python
    code-point offsets and JavaScript UTF-16 indexing.
    """

    text: str = Field(min_length=1)
    start_offset: int = Field(ge=0, description="Zero-based character offset in final Markdown, inclusive")
    end_offset: int = Field(gt=0, description="Zero-based character offset in final Markdown, exclusive")
    page_number: int | None = Field(default=None, ge=1)
    paragraph_index: int | None = Field(default=None, ge=0)
    section_heading: str | None = None
    audio_start_seconds: float | None = Field(default=None, ge=0)
    audio_end_seconds: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_ranges(self) -> "SourceSegment":
        if self.end_offset <= self.start_offset:
            raise ValueError("end_offset must be greater than start_offset")
        if (
            self.audio_start_seconds is not None
            and self.audio_end_seconds is not None
            and self.audio_end_seconds < self.audio_start_seconds
        ):
            raise ValueError("audio_end_seconds must be greater than or equal to audio_start_seconds")
        return self


class ConversionResult(BaseModel):
    """Structured Markdown output and provenance metadata from a converter."""

    markdown: str = Field(min_length=1)
    original_filename: str | None = None
    detected_mime_type: str = Field(min_length=1)
    source_type: SourceType
    converter_name: str = Field(min_length=1)
    character_count: int = Field(ge=0)
    conversion_duration_seconds: float = Field(ge=0)
    page_count: int | None = Field(default=None, ge=0)
    audio_duration_seconds: float | None = Field(default=None, ge=0)
    detected_language: str | None = None
    warnings: list[ConversionWarning] = Field(default_factory=list)
    segments: list[SourceSegment] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> "ConversionResult":
        if not self.markdown.strip():
            raise ValueError("markdown must contain non-whitespace content")
        if self.character_count != len(self.markdown):
            raise ValueError("character_count must equal len(markdown)")
        md_len = len(self.markdown)
        for index, segment in enumerate(self.segments):
            if segment.text != self.markdown[segment.start_offset : segment.end_offset]:
                raise ValueError(f"segment[{index}] text does not match its Markdown slice")
            if segment.end_offset > md_len:
                raise ValueError(
                    f"segment[{index}] end_offset ({segment.end_offset}) exceeds markdown length ({md_len})"
                )
        return self

    def to_source_metadata(self, *, byte_size: int) -> SourceMetadata:
        """Build a `SourceMetadata` view from this conversion result."""
        return SourceMetadata(
            original_filename=self.original_filename,
            detected_mime_type=self.detected_mime_type,
            source_type=self.source_type,
            converter_name=self.converter_name,
            byte_size=byte_size,
            page_count=self.page_count,
            audio_duration_seconds=self.audio_duration_seconds,
            detected_language=self.detected_language,
        )


class ValidatedInput(BaseModel):
    """Validated input payload passed to a converter."""

    model_config = ConfigDict(frozen=True)

    content: bytes
    filename: str | None = None
    safe_filename: str | None = None
    extension: str = ""
    mime_type: str = Field(min_length=1)
    source_type: SourceType
    byte_size: int = Field(ge=1)
