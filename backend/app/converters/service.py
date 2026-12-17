"""Orchestration service for validating, dispatching, timing, and normalizing conversions."""

from __future__ import annotations

import logging
import asyncio
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from time import perf_counter

from app.config import Settings, get_settings
from app.converters.contracts import ConversionResult, SourceType
from app.converters.errors import (
    ConversionError,
    ConversionFailedError,
    ConversionTimeoutError,
)
from app.converters.normalization import normalize_conversion_result
from app.converters.registry import ConverterRegistry
from app.converters.validation import validate_input

logger = logging.getLogger("briefready.converters")


class ConversionService:
    """Executes input validation, converter lookup, timeout control, and normalization."""

    def __init__(self, registry: ConverterRegistry, settings: Settings | None = None) -> None:
        self._registry = registry
        self._settings = settings

    @property
    def registry(self) -> ConverterRegistry:
        return self._registry

    async def convert_bytes_async(self, content: bytes, **kwargs: object) -> ConversionResult:
        """Run validation, model loading, and conversion off the FastAPI event loop."""
        return await asyncio.to_thread(self.convert_bytes, content, **kwargs)

    def convert_bytes(
        self,
        content: bytes,
        *,
        filename: str | None = None,
        declared_mime_type: str | None = None,
        source_type_hint: SourceType | None = None,
        timeout_seconds: float | None = None,
        max_bytes_override: int | None = None,
    ) -> ConversionResult:
        """Validate and convert raw bytes into a normalized `ConversionResult`."""
        cfg = self._settings or get_settings()
        validated = validate_input(
            content,
            filename=filename,
            declared_mime_type=declared_mime_type,
            source_type_hint=source_type_hint,
            settings=cfg,
            max_bytes_override=max_bytes_override,
        )
        converter = self._registry.resolve(validated)
        budget = timeout_seconds if timeout_seconds is not None else cfg.conversion_timeout_seconds

        started = perf_counter()
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="converter")
        future = executor.submit(converter.convert, validated)
        try:
            raw_result = future.result(timeout=budget)
        except FutureTimeoutError as exc:
            future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
            logger.warning(
                "Conversion timed out: converter=%s source_type=%s byte_size=%d timeout=%.2fs",
                converter.name,
                validated.source_type.value,
                validated.byte_size,
                budget,
            )
            raise ConversionTimeoutError(
                f"Conversion timed out after {budget:.1f}s",
                details={"converter": converter.name, "timeout_seconds": budget},
            ) from exc
        except ConversionError:
            executor.shutdown(wait=False)
            raise
        except Exception as exc:
            executor.shutdown(wait=False)
            logger.exception(
                "Conversion failed unexpectedly: converter=%s source_type=%s byte_size=%d",
                converter.name,
                validated.source_type.value,
                validated.byte_size,
            )
            raise ConversionFailedError(
                f"Converter '{converter.name}' failed: {type(exc).__name__}",
                details={"converter": converter.name},
            ) from exc
        else:
            executor.shutdown(wait=False)

        elapsed = perf_counter() - started
        normalized = normalize_conversion_result(raw_result)
        duration = normalized.conversion_duration_seconds if normalized.conversion_duration_seconds > 0 else elapsed
        final_result = normalized.model_copy(update={"conversion_duration_seconds": duration})

        logger.info(
            "Conversion succeeded: converter=%s source_type=%s byte_size=%d chars=%d duration=%.3fs warnings=%d",
            final_result.converter_name,
            final_result.source_type.value,
            validated.byte_size,
            final_result.character_count,
            final_result.conversion_duration_seconds,
            len(final_result.warnings),
        )
        return final_result
