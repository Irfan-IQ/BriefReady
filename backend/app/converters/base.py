"""Abstract converter interface for multimodal input conversion."""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.converters.contracts import ConversionResult, SourceType, ValidatedInput


class BaseConverter(ABC):
    """Common interface implemented by all deterministic/local input converters."""

    name: str = "base"
    supported_source_types: tuple[SourceType, ...] = ()
    supported_extensions: tuple[str, ...] = ()
    supported_mime_types: tuple[str, ...] = ()

    def supports(self, validated_input: ValidatedInput) -> bool:
        """Return True if this converter can handle the validated input."""
        if self.supported_source_types and validated_input.source_type not in self.supported_source_types:
            return False
        ext_match = bool(self.supported_extensions and validated_input.extension in self.supported_extensions)
        mime_match = bool(self.supported_mime_types and validated_input.mime_type in self.supported_mime_types)
        if self.supported_extensions or self.supported_mime_types:
            return ext_match or mime_match
        return True

    @abstractmethod
    def convert(self, validated_input: ValidatedInput) -> ConversionResult:
        """Convert validated input bytes into a structured `ConversionResult`."""
