# Input Conversion Subsystem Progress

## Completed Work

### Phase 1: Independent Input Conversion Foundation

Created the standalone `backend/app/converters/` subsystem without modifying the existing analysis pipeline, database models, routes, or `backend/app/analysis/ingest.py`:

- `backend/app/converters/errors.py`: Typed exception hierarchy rooted at `ConversionError` (`UnsupportedFormatError`, `InvalidFileError`, `EmptyInputError`, `FileSizeLimitError`, `MissingDependencyError`, `ConversionTimeoutError`, `ConversionFailedError`), each carrying `code`, `message`, `http_status`, and optional `details`.
- `backend/app/converters/contracts.py`: Pydantic v2 contracts (`SourceType`, `ConversionWarning`, `SourceMetadata`, `SourceSegment`, `ConversionResult`, `ValidatedInput`) with strict range, character count, and segment offset validation.
- `backend/app/converters/base.py`: `BaseConverter` abstract interface defining `name`, `supported_source_types`, `supported_extensions`, `supported_mime_types`, `supports()`, and `convert()`.
- `backend/app/converters/validation.py`: Shared validation foundations (`sanitize_filename`, `extract_extension`, `validate_input`) covering path-traversal prevention, control/null byte rejection, configurable per-modality size limits, extension/MIME resolution, and magic-byte verification.
- `backend/app/converters/normalization.py`: Deterministic Markdown normalizer (`normalize_markdown_with_map`, `normalize_segments`, `normalize_conversion_result`) that normalizes line endings and excessive blank lines while preserving all content and remapping `SourceSegment` offsets to the final Markdown.
- `backend/app/converters/registry.py`: `ConverterRegistry` for registering, unregistering, listing, and resolving converters from `ValidatedInput`.
- `backend/app/converters/service.py`: `ConversionService` orchestrating validation, registry resolution, timeout-bounded execution, normalization, and metadata-only logging (never logging uploaded content or transcripts).
- `backend/app/converters/__init__.py`: Public package exports.
- `backend/app/config.py`: Added `conversion_max_file_bytes`, `conversion_max_text_bytes`, `conversion_max_audio_bytes`, `conversion_timeout_seconds`, and `conversion_max_filename_length` to `Settings`.
- `backend/tests/test_converters_foundation.py`: Unit tests using fake converters covering independent imports (no `spacy` or `google.genai` loaded), registry resolution, offset remapping after normalization, validation failures, contract invariants, error propagation, timeouts, and unchanged `app.analysis.ingest` behavior.

## Architectural Decisions

- **Complete isolation from analysis**: `app.converters` has zero imports from `app.analysis`, `app.engines`, `app.db`, or `app.routes`.
- **Offset-preserving normalization**: `normalize_markdown_with_map` builds an O(N) character index map so `SourceSegment.start_offset` and `end_offset` always remain valid slices into the final normalized `ConversionResult.markdown`.
- **Non-blocking timeout enforcement**: `ConversionService` runs synchronous converters in a single-worker `ThreadPoolExecutor` and shuts down with `wait=False` on timeout so timed-out requests do not block the caller.
- **Metadata-only logging**: `ConversionService` logs only converter name, source type, byte size, character count, duration, and warning count.

## Public Interfaces

- `app.converters.ConversionService.convert_bytes(content, *, filename=None, declared_mime_type=None, source_type_hint=None, timeout_seconds=None, max_bytes_override=None) -> ConversionResult`
- `app.converters.ConverterRegistry` (`register`, `unregister`, `get`, `list_converters`, `resolve`)
- `app.converters.BaseConverter` (`supports`, `convert`)
- `app.converters.validate_input`, `sanitize_filename`, `extract_extension`
- `app.converters.normalize_conversion_result`, `normalize_markdown_with_map`, `normalize_segments`
- `app.converters` contracts & errors (`ConversionResult`, `SourceSegment`, `SourceMetadata`, `ConversionWarning`, `SourceType`, `ValidatedInput`, `ConversionError` subclasses)

## Dependencies

- No new third-party dependencies were added in Phase 1 (uses existing `pydantic`, `pydantic-settings`, and Python standard library).

## Remaining Tasks

- Implement concrete converters for direct pasted text / plain text / Markdown / CSV.
- Implement deterministic document converters (PDF, DOCX) with lazy optional dependency imports.
- Implement audio and browser-captured voice recording transcription converters with lazy model initialization.
- Expose dedicated conversion API endpoint(s) and rate limiting in a later phase.

## Exact Test Commands

From `backend/`:

```powershell
# Phase 1 converter foundation tests
.venv\Scripts\python.exe -m pytest -q tests/test_converters_foundation.py

# Full backend suite in mock mode
$env:ANALYSIS_PROVIDER="mock"; .venv\Scripts\python.exe -m pytest -q
```
