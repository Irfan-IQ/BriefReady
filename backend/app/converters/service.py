"""Orchestration service for validating, dispatching, timing, and normalizing conversions."""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from threading import Semaphore
from time import perf_counter

from app.config import Settings, get_settings
from app.converters.contracts import ConversionResult, SourceType
from app.converters.errors import (
    ConversionError,
    ConversionFailedError,
    ConversionTimeoutError,
    TranscriptionOverloadError,
)
from app.converters.normalization import normalize_conversion_result
from app.converters.registry import ConverterRegistry
from app.converters.validation import validate_input

logger = logging.getLogger("briefready.converters")


class _ConcurrencyGate:
    """Bounded concurrency gate whose slots are released only when work actually finishes."""

    def __init__(self, max_concurrent: int) -> None:
        self._max_concurrent = max_concurrent
        self._semaphore = Semaphore(max_concurrent)

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    def try_acquire(self, *, timeout_seconds: float = 0.0) -> bool:
        if timeout_seconds <= 0:
            return self._semaphore.acquire(blocking=False)
        return self._semaphore.acquire(blocking=True, timeout=timeout_seconds)

    def release(self) -> None:
        self._semaphore.release()


class ConversionService:
    """Executes input validation, converter lookup, timeout control, and normalization."""

    def __init__(self, registry: ConverterRegistry, settings: Settings | None = None) -> None:
        self._registry = registry
        self._settings = settings
        cfg = settings or get_settings()
        self._audio_gate = _ConcurrencyGate(cfg.conversion_audio_max_concurrent)
        self._document_gate = _ConcurrencyGate(cfg.conversion_document_max_concurrent)
        self._audio_executor = ThreadPoolExecutor(
            max_workers=cfg.conversion_audio_max_concurrent,
            thread_name_prefix="conversion-audio",
        )
        self._document_executor = ThreadPoolExecutor(
            max_workers=cfg.conversion_document_max_concurrent,
            thread_name_prefix="conversion-document",
        )
        self._closed = False

    @property
    def registry(self) -> ConverterRegistry:
        return self._registry

    def shutdown(self, *, wait: bool = True) -> None:
        """Stop accepting work and clean up the bounded conversion pools."""
        if self._closed:
            return
        self._closed = True
        self._audio_executor.shutdown(wait=wait, cancel_futures=True)
        self._document_executor.shutdown(wait=wait, cancel_futures=True)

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
        language: str | None = None,
        timeout_seconds: float | None = None,
        max_bytes_override: int | None = None,
    ) -> ConversionResult:
        """Validate and convert raw bytes into a normalized `ConversionResult`."""
        if self._closed:
            raise ConversionFailedError("Conversion service is shut down")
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
        is_audio = validated.source_type in {SourceType.AUDIO, SourceType.VOICE}
        if timeout_seconds is not None:
            budget = timeout_seconds
        elif is_audio:
            budget = cfg.conversion_audio_timeout_seconds
        else:
            budget = cfg.conversion_timeout_seconds

        gate = self._audio_gate if is_audio else self._document_gate
        executor = self._audio_executor if is_audio else self._document_executor
        queue_timeout = cfg.conversion_audio_queue_timeout_seconds if is_audio else cfg.conversion_document_queue_timeout_seconds
        if not gate.try_acquire(timeout_seconds=queue_timeout):
            logger.warning(
                "Conversion capacity exhausted: source_type=%s byte_size=%d",
                validated.source_type.value,
                validated.byte_size,
            )
            raise TranscriptionOverloadError(
                "Conversion service is busy; please retry shortly",
                details={"max_concurrent": gate.max_concurrent},
            )

        def _run_converter() -> ConversionResult:
            try:
                if language is not None and is_audio and hasattr(converter, "convert_with_language"):
                    return converter.convert_with_language(validated, language=language)  # type: ignore[attr-defined]
                return converter.convert(validated)
            finally:
                # Release capacity only when the worker actually finishes, even if the caller timed out.
                gate.release()

        started = perf_counter()
        try:
            future = executor.submit(_run_converter)
        except Exception:
            gate.release()
            raise
        try:
            raw_result = future.result(timeout=budget)
        except FutureTimeoutError as exc:
            # If the task had not started, its finally block will not run.
            # Release the gate only for that cancellation case; running native
            # work retains capacity until its worker exits.
            if future.cancel():
                gate.release()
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
            raise
        except Exception as exc:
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
            pass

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
