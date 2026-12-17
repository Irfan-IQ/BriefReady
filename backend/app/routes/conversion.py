"""Independent multimodal input conversion API.

Conversion is intentionally stateless: it returns extracted Markdown and
provenance only. A reverse proxy should also enforce a request body limit;
the bounded UploadFile reader below is defense in depth for application code.
"""

from __future__ import annotations

import importlib.util
import shutil
from functools import lru_cache

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.config import Settings, get_settings
from app.converters import ConversionResult, ConversionService, ConversionWarning, SourceType, create_default_registry
from app.converters.errors import ConversionError, FileSizeLimitError
from app.converters.validation import extract_extension
from app.rate_limit import TokenBucketLimiter

router = APIRouter(prefix="/api/v1/inputs", tags=["conversion"])

_conversion_limiter: TokenBucketLimiter | None = None
_conversion_limiter_config: tuple[int, float] | None = None
_FRONTEND_ATTACHMENT_LIMIT = 20_000


class NormalizeRequest(BaseModel):
    """Direct text input; deliberately independent of `ClientInput`."""

    model_config = ConfigDict(populate_by_name=True)

    text: str = Field(min_length=1)
    format: str = Field(default="plain", pattern=r"^(plain|text|markdown)$")


@lru_cache
def get_conversion_service() -> ConversionService:
    settings = get_settings()
    return ConversionService(create_default_registry(), settings=settings)


def _identity(request: Request) -> str:
    # Conversion access is intentionally available to guests. A client cookie
    # is not an authenticated identity and must not select a new bucket.
    return f"ip:{request.client.host if request.client else 'unknown'}"


def _check_rate_limit(request: Request) -> None:
    global _conversion_limiter, _conversion_limiter_config
    settings = get_settings()
    config = (settings.conversion_rate_limit_capacity, settings.conversion_rate_limit_refill_per_second)
    if _conversion_limiter is None or _conversion_limiter_config != config:
        _conversion_limiter = TokenBucketLimiter(capacity=config[0], refill_per_second=config[1], max_buckets=10_000, bucket_ttl_seconds=3600)
        _conversion_limiter_config = config
    if not _conversion_limiter.check_and_consume(_identity(request)):
        raise HTTPException(
            status_code=429,
            detail={"code": "conversion_rate_limited", "message": "Too many conversion requests; try again shortly"},
        )


def _raise_conversion_error(conversion_error: ConversionError) -> None:
    detail = {"code": conversion_error.code, "message": conversion_error.message}
    if conversion_error.details:
        detail["details"] = conversion_error.details
    raise HTTPException(status_code=conversion_error.http_status, detail=detail) from conversion_error


async def _read_bounded(upload: UploadFile, *, limit: int) -> bytes:
    """Read at most limit+1 bytes, never relying on an untrusted Content-Length."""
    upload_chunks: list[bytes] = []
    total_bytes = 0
    read_chunk_size = 1024 * 1024
    while True:
        upload_chunk = await upload.read(min(read_chunk_size, limit + 1 - total_bytes))
        if not upload_chunk:
            break
        upload_chunks.append(upload_chunk)
        total_bytes += len(upload_chunk)
        if total_bytes > limit:
            raise FileSizeLimitError(
                f"Input size exceeds maximum allowed limit ({limit} bytes)",
                details={"max_bytes": limit},
            )
    return b"".join(upload_chunks)


def _upload_limit(uploaded_file: UploadFile, source_type_hint: SourceType | None, settings: Settings) -> int:
    filename = uploaded_file.filename or ""
    extension = extract_extension(filename)
    if source_type_hint in {SourceType.AUDIO, SourceType.VOICE} or extension in {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm", ".aac"}:
        return settings.conversion_max_audio_bytes
    if extension in {".txt", ".md", ".markdown", ".csv"} or (uploaded_file.content_type or "").lower().startswith("text/"):
        return settings.conversion_max_text_bytes
    return settings.conversion_max_file_bytes


def _with_frontend_warning(conversion_result: ConversionResult) -> ConversionResult:
    if conversion_result.character_count <= _FRONTEND_ATTACHMENT_LIMIT:
        return conversion_result
    warning = {
        "code": "frontend_attachment_limit_exceeded",
        "message": "Converted content exceeds the frontend attachment limit of 20,000 characters; complete Markdown is returned.",
        "severity": "warning",
    }
    return conversion_result.model_copy(update={"warnings": [*conversion_result.warnings, ConversionWarning.model_validate(warning)]})


@router.post("/convert", response_model=ConversionResult)
async def convert_input(
    request: Request,
    file: UploadFile,
    source_type: SourceType | None = Form(default=None),
    language: str | None = Form(default=None, max_length=35),
    service: ConversionService = Depends(get_conversion_service),
) -> ConversionResult:
    _check_rate_limit(request)
    app_settings = get_settings()
    try:
        uploaded_content = await _read_bounded(file, limit=_upload_limit(file, source_type, app_settings))
        conversion_result = await service.convert_bytes_async(
            uploaded_content,
            filename=file.filename,
            declared_mime_type=file.content_type,
            source_type_hint=source_type,
            language=language.strip() if language and language.strip() else None,
        )
        return _with_frontend_warning(conversion_result)
    except ConversionError as conversion_error:
        _raise_conversion_error(conversion_error)


@router.post("/normalize", response_model=ConversionResult)
async def normalize_input(
    payload: NormalizeRequest,
    request: Request,
    service: ConversionService = Depends(get_conversion_service),
) -> ConversionResult:
    _check_rate_limit(request)
    source_filename = "input.md" if payload.format == "markdown" else None
    source_mime_type = "text/markdown" if payload.format == "markdown" else "text/plain"
    try:
        conversion_result = await service.convert_bytes_async(
            payload.text.encode("utf-8"),
            filename=source_filename,
            declared_mime_type=source_mime_type,
            source_type_hint=SourceType.TEXT,
        )
        return _with_frontend_warning(conversion_result)
    except ConversionError as conversion_error:
        _raise_conversion_error(conversion_error)


@router.get("/capabilities")
def conversion_capabilities(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Report static capability metadata without constructing/loading Whisper."""
    registry = create_default_registry()
    supported_extensions = sorted({extension for converter in registry.list_converters() for extension in converter.supported_extensions})
    supported_mime_types = sorted({mime for converter in registry.list_converters() for mime in converter.supported_mime_types})
    optional_dependency_availability = {
        "pymupdf": importlib.util.find_spec("fitz") is not None,
        "python_docx": importlib.util.find_spec("docx") is not None,
        "faster_whisper": importlib.util.find_spec("faster_whisper") is not None,
        "libreoffice": shutil.which(settings.conversion_libreoffice_binary) is not None,
        "tesseract": shutil.which("tesseract") is not None,
    }
    return {
        "formats": supported_extensions,
        "supported_formats": supported_extensions,
        "mime_types": supported_mime_types,
        "limits": {
            "max_file_bytes": settings.conversion_max_file_bytes,
            "max_text_bytes": settings.conversion_max_text_bytes,
            "max_audio_bytes": settings.conversion_max_audio_bytes,
            "max_audio_duration_seconds": settings.conversion_max_audio_duration_seconds,
        },
        "size_limits": {
            "max_file_bytes": settings.conversion_max_file_bytes,
            "max_text_bytes": settings.conversion_max_text_bytes,
            "max_audio_bytes": settings.conversion_max_audio_bytes,
        },
        "audio_duration_limit_seconds": settings.conversion_max_audio_duration_seconds,
        "optional_dependencies": optional_dependency_availability,
        "features": {
            "ocr": {"enabled": settings.conversion_pdf_ocr_enabled, "dependency_available": optional_dependency_availability["tesseract"]},
            "legacy_doc": {"enabled": settings.conversion_legacy_doc_enabled, "dependency_available": optional_dependency_availability["libreoffice"]},
            "whisper": {"enabled": True, "dependency_available": optional_dependency_availability["faster_whisper"], "readiness": "unknown"},
        },
        "frontend_attachment_limit": _FRONTEND_ATTACHMENT_LIMIT,
    }
