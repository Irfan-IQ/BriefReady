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

_conversion_limiter = TokenBucketLimiter(capacity=20, refill_per_second=20 / 60)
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
    settings = get_settings()
    session = request.cookies.get(settings.session_cookie_name)
    if session:
        return f"sess:{session[:16]}"
    return f"ip:{request.client.host if request.client else 'unknown'}"


def _check_rate_limit(request: Request) -> None:
    if not _conversion_limiter.check_and_consume(_identity(request)):
        raise HTTPException(
            status_code=429,
            detail={"code": "conversion_rate_limited", "message": "Too many conversion requests; try again shortly"},
        )


def _raise_conversion_error(exc: ConversionError) -> None:
    detail = {"code": exc.code, "message": exc.message}
    if exc.details:
        detail["details"] = exc.details
    raise HTTPException(status_code=exc.http_status, detail=detail) from exc


async def _read_bounded(upload: UploadFile, *, limit: int) -> bytes:
    """Read at most limit+1 bytes, never relying on an untrusted Content-Length."""
    chunks: list[bytes] = []
    total = 0
    chunk_size = 1024 * 1024
    while True:
        chunk = await upload.read(min(chunk_size, limit + 1 - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
        if total > limit:
            raise FileSizeLimitError(
                f"Input size exceeds maximum allowed limit ({limit} bytes)",
                details={"max_bytes": limit},
            )
    return b"".join(chunks)


def _upload_limit(upload: UploadFile, source_type: SourceType | None, settings: Settings) -> int:
    filename = upload.filename or ""
    extension = extract_extension(filename)
    if source_type in {SourceType.AUDIO, SourceType.VOICE} or extension in {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm", ".aac"}:
        return settings.conversion_max_audio_bytes
    if extension in {".txt", ".md", ".markdown", ".csv"} or (upload.content_type or "").lower().startswith("text/"):
        return settings.conversion_max_text_bytes
    return settings.conversion_max_file_bytes


def _with_frontend_warning(result: ConversionResult) -> ConversionResult:
    if result.character_count <= _FRONTEND_ATTACHMENT_LIMIT:
        return result
    warning = {
        "code": "frontend_attachment_limit_exceeded",
        "message": "Converted content exceeds the frontend attachment limit of 20,000 characters; complete Markdown is returned.",
        "severity": "warning",
    }
    return result.model_copy(update={"warnings": [*result.warnings, ConversionWarning.model_validate(warning)]})


@router.post("/convert", response_model=ConversionResult)
async def convert_input(
    request: Request,
    file: UploadFile,
    source_type: SourceType | None = Form(default=None),
    language: str | None = Form(default=None, max_length=35),
    service: ConversionService = Depends(get_conversion_service),
) -> ConversionResult:
    _check_rate_limit(request)
    settings = get_settings()
    try:
        content = await _read_bounded(file, limit=_upload_limit(file, source_type, settings))
        result = await service.convert_bytes_async(
            content,
            filename=file.filename,
            declared_mime_type=file.content_type,
            source_type_hint=source_type,
            language=language.strip() if language and language.strip() else None,
        )
        return _with_frontend_warning(result)
    except ConversionError as exc:
        _raise_conversion_error(exc)


@router.post("/normalize", response_model=ConversionResult)
async def normalize_input(
    payload: NormalizeRequest,
    request: Request,
    service: ConversionService = Depends(get_conversion_service),
) -> ConversionResult:
    _check_rate_limit(request)
    filename = "input.md" if payload.format == "markdown" else None
    mime = "text/markdown" if payload.format == "markdown" else "text/plain"
    try:
        result = await service.convert_bytes_async(
            payload.text.encode("utf-8"),
            filename=filename,
            declared_mime_type=mime,
            source_type_hint=SourceType.TEXT,
        )
        return _with_frontend_warning(result)
    except ConversionError as exc:
        _raise_conversion_error(exc)


@router.get("/capabilities")
def conversion_capabilities(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Report static capability metadata without constructing/loading Whisper."""
    registry = create_default_registry()
    formats = sorted({extension for converter in registry.list_converters() for extension in converter.supported_extensions})
    mime_types = sorted({mime for converter in registry.list_converters() for mime in converter.supported_mime_types})
    dependencies = {
        "pymupdf": importlib.util.find_spec("fitz") is not None,
        "python_docx": importlib.util.find_spec("docx") is not None,
        "faster_whisper": importlib.util.find_spec("faster_whisper") is not None,
        "libreoffice": shutil.which(settings.conversion_libreoffice_binary) is not None,
        "tesseract": shutil.which("tesseract") is not None,
    }
    return {
        "formats": formats,
        "supported_formats": formats,
        "mime_types": mime_types,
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
        "optional_dependencies": dependencies,
        "frontend_attachment_limit": _FRONTEND_ATTACHMENT_LIMIT,
    }
