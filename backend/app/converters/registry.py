"""Converter registry for selecting a converter based on validated input."""

from __future__ import annotations

from app.converters.base import BaseConverter
from app.converters.contracts import ValidatedInput
from app.converters.errors import UnsupportedFormatError


class ConverterRegistry:
    """Registry that resolves a validated input to a matching converter."""

    def __init__(self) -> None:
        self._converters: dict[str, BaseConverter] = {}

    def register(self, converter: BaseConverter, *, replace: bool = False) -> None:
        """Register a converter instance by its unique `name`."""
        if not replace and converter.name in self._converters:
            raise ValueError(f"Converter '{converter.name}' is already registered")
        self._converters[converter.name] = converter

    def unregister(self, name: str) -> None:
        """Remove a converter by name if present."""
        self._converters.pop(name, None)

    def get(self, name: str) -> BaseConverter | None:
        """Return a registered converter by name, or None."""
        return self._converters.get(name)

    def list_converters(self) -> list[BaseConverter]:
        """Return registered converters in registration order."""
        return list(self._converters.values())

    def resolve(self, validated_input: ValidatedInput) -> BaseConverter:
        """Select the most specific converter deterministically.

        An exact extension wins over an exact MIME match, and registration
        order is retained as the final tie-breaker for custom converters.
        """
        matches: list[tuple[int, int, BaseConverter]] = []
        for order, converter in enumerate(self._converters.values()):
            if converter.supports(validated_input):
                extension_match = validated_input.extension in converter.supported_extensions
                mime_match = validated_input.mime_type in converter.supported_mime_types
                matches.append((2 if extension_match else 1 if mime_match else 0, -order, converter))
        if matches:
            return max(matches, key=lambda item: (item[0], item[1]))[2]
        raise UnsupportedFormatError(
            f"No converter registered for {validated_input.source_type.value} "
            f"({validated_input.extension or validated_input.mime_type})"
        )


def register_default_converters(registry: ConverterRegistry) -> ConverterRegistry:
    """Register all built-in converters into `registry`."""
    from app.converters.csv_converter import CsvConverter
    from app.converters.audio_converter import AudioConverter
    from app.converters.docx_converter import DocxConverter, LegacyDocConverter
    from app.converters.pdf_converter import PdfConverter
    from app.converters.text import MarkdownConverter, TextConverter

    for converter in (TextConverter(), MarkdownConverter(), CsvConverter(), PdfConverter(), DocxConverter(), LegacyDocConverter(), AudioConverter()):
        registry.register(converter, replace=True)
    return registry


def create_default_registry() -> ConverterRegistry:
    """Create a `ConverterRegistry` pre-populated with all built-in converters."""
    return register_default_converters(ConverterRegistry())
