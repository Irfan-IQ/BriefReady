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

### Phase 2: Text, Markdown, and CSV Conversion

Implemented faithful, deterministic converters for direct pasted text, `.txt`, `.md`, `.markdown`, and `.csv` without modifying the frontend or analysis pipeline:

- `backend/app/converters/text_decoding.py`: Shared text decoder (`decode_text_bytes`, `DecodedText`) supporting UTF-8, UTF-8 BOM (`utf-8-sig`), UTF-16 (BOM and BOM-less LE/BE heuristic), and controlled `charset-normalizer` fallback (`errors="strict"`, chaos threshold `<= 0.2` with explicit `fallback_encoding` warning). Rejects binary files masquerading as text (magic-byte signatures, stray null bytes, excessive control characters) and empty/BOM-only/whitespace-only inputs, and strips invalid control characters while preserving `\t`, `\n`, `\r`, indentation, and punctuation.
- `backend/app/converters/validation.py` & `backend/app/converters/normalization.py`: Updated text validation to use `decode_text_bytes` (enabling UTF-16 and controlled fallback encodings while still rejecting binary payloads) and updated `normalize_markdown_with_map` to strip invalid control characters while preserving offset mapping.
- `backend/app/converters/text.py`: Implemented `TextConverter` (direct pasted text and `.txt`) and `MarkdownConverter` (`.md`, `.markdown`) with `build_text_segments` preserving Markdown headings, lists, fenced code blocks, tables, links, negations, deadlines, and monetary amounts while populating valid `SourceSegment` offsets.
- `backend/app/converters/csv_converter.py`: Implemented `CsvConverter` (`.csv`) using Python's `csv.reader(..., strict=True)` to convert CSV into GitHub-Flavored Markdown tables, preserving exact cell values (leading zeros, currency, dates, quoted commas), escaping `|` as `\|`, preserving multiline cells via `<br>`, padding ragged rows with a warning, and raising `InvalidFileError` on malformed CSV.
- `backend/app/converters/registry.py` & `backend/app/converters/__init__.py`: Added `register_default_converters` and `create_default_registry` and exported all Phase 2 converters and helpers.
- `backend/tests/test_converters_text_csv.py`: Unit tests covering direct pasted text, `.txt`, `.md`, `.markdown`, `.csv`, UTF-8/BOM/UTF-16, `charset-normalizer` fallback and undecodable rejection, multilingual Unicode, CRLF/control-character normalization, Markdown code blocks/tables/links, CSV quoted commas/multiline cells/pipe escaping, empty/binary/malformed inputs, and preservation of negations, deadlines, and monetary amounts.

### Phase 3: Structured PDF Conversion

Implemented deterministic PDF extraction in `backend/app/converters/pdf_converter.py` using PyMuPDF. It validates signatures, rejects corrupt, encrypted, empty, and over-limit documents, extracts page by page, preserves page/paragraph provenance, recognizes likely headings and bullet lists, converts detected tables to Markdown, and excludes table regions from ordinary text extraction. Column ordering is applied when reliable and uncertain layouts emit warnings.

Image-only pages are detected individually. Tesseract OCR is opt-in (`conversion_pdf_ocr_enabled`) and runs only on pages without meaningful embedded text; disabled or unavailable OCR produces explicit page warnings. A document with no extracted content does not become a successful empty conversion. PDF page limits and OCR language/DPI are configurable in `Settings`.

PyMuPDF is dual-licensed under AGPLv3 or a commercial Artifex license. This implementation does not change the project license. Before distributing a closed-source or networked proprietary release, the project must satisfy the applicable AGPL obligations or obtain a commercial license. OCR is separate: it requires optional `pytesseract` and Pillow packages plus the Tesseract executable and language data.

### Phase 4: Structured Word Document Conversion

Implemented `DocxConverter` with lazy `python-docx` loading and validated ZIP-container handling. It limits ZIP members and decompressed size, rejects unsafe paths and suspicious compression ratios, preserves body paragraph/table order, converts heading styles and nested lists to Markdown, retains practical bold/italic/hyperlink formatting, converts tables, deduplicates repeated headers/footers, records paragraph indices, section headings, and source offsets, and emits warnings for images, floating text boxes, embedded objects, macros, and ambiguous merged cells. Macros, embedded objects, and external references are never executed.

Implemented `LegacyDocConverter` as an optional LibreOffice headless adapter for legacy `.doc` files. It detects `soffice`, uses an isolated temporary profile and directory, invokes subprocesses without `shell=True`, applies a strict timeout and output-size bound, disables normal UI/macro behavior with headless safe-mode flags, and cleans up generated files. If LibreOffice is unavailable it returns `MissingDependencyError`; LibreOffice is not installed automatically and is not required at startup.

## Architectural Decisions

### Phase 5: Audio Transcription

Added a provider-neutral `TranscriptionProvider` contract, immutable transcription/segment data, and a deterministic `FakeTranscriptionProvider`. `AudioConverter` consumes that contract, so a remote Whisper provider can be substituted without changing `BaseConverter` or `ConversionResult`. The default `FasterWhisperProvider` lazily imports faster-whisper and caches one model per configuration per process under a thread lock. The shared registry now includes the audio converter for MP3, WAV, M4A, OGG, FLAC, WebM, and AAC, including `SourceType.VOICE` hints.

The provider passes uploaded bytes through faster-whisper's PyAV decoder, requests `task="transcribe"`, uses automatic language detection unless a language is supplied, and enables VAD by default. It materializes the lazy inference generator before closing the audio stream. The converter orders segments by timestamp, preserves start/end times and exact text offsets in readable timestamped Markdown, and never adds speaker names, summaries, or inferred requirements. Low average token log probability, high no-speech score, and high compression ratio produce review warnings; these scores are heuristics, not calibrated correctness probabilities. Silence yields `EmptyInputError`; malformed or unsupported audio yields `InvalidFileError`; missing dependencies and unavailable models have distinct 503 errors.

Install audio dependencies separately from document conversion with `pip install -r requirements-audio.txt` from `backend/`. Defaults are `WHISPER_MODEL=base`, `WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE_TYPE=int8`, and `WHISPER_VAD_ENABLED=true`. `WHISPER_DOWNLOAD_ROOT` can set a custom model cache directory; otherwise faster-whisper uses the standard Hugging Face cache (typically `~/.cache/huggingface/hub`, or the location set by `HF_HOME` / `HF_HUB_CACHE`). The first transcription request downloads the selected model if it is not cached, then loads it into memory. This cold start needs network access, disk space, and a longer conversion timeout than the normal 30-second default. For offline deployments, predownload the model and set `WHISPER_LOCAL_FILES_ONLY=true`. Subsequent requests in the same process reuse the model; each worker process has its own instance. PyAV normally provides codec libraries through its wheel, so a separate system FFmpeg executable is not required for supported formats/codecs.

`ConversionService.convert_bytes_async(...)` runs the synchronous conversion path in a worker thread for future FastAPI routes. `AudioConverter.convert_with_language(validated_input, language="es")` exposes per-request language override; `convert()` uses the optional constructor language or automatic detection. No routes or analysis pipeline were changed in this phase.

### Phase 7: Independent Input Conversion API

Exposed the completed conversion subsystem through `backend/app/routes/conversion.py` and registered it from `backend/app/main.py`:

- `POST /api/v1/inputs/convert` accepts bounded multipart uploads, optional validated `source_type`, and an optional transcription `language` override.
- `POST /api/v1/inputs/normalize` accepts direct text plus `format: "plain" | "text" | "markdown"` metadata and returns the same independent `ConversionResult` contract.
- `GET /api/v1/inputs/capabilities` reports supported extensions/MIME types, configured byte and audio-duration limits, and optional dependency availability. It uses module discovery only and never imports or loads a Whisper model.
- Conversion has its own token-bucket limiter and remains guest-accessible like the stateless analysis flow. It does not call `quickAnalysis()`, `analyze()`, Gemini, or create application records.
- Uploads are read in bounded chunks with a `limit + 1` guard. Deployments must also configure a reverse-proxy/server request-body limit; application-level checks are defense in depth.
- Conversion exceptions use the existing `{"error": {"code", "message", "details"}}` envelope and preserve status distinctions for size, format, invalid content, overload, missing dependencies, and timeout failures.
- Results over the frontend's 20,000-character attachment limit include a warning while returning complete Markdown. A future frontend can pass `result.markdown` directly as `ClientInput.text`; no analysis contract change is required.
- Added `python-multipart` to the backend runtime dependencies and `backend/tests/test_conversion_api.py` integration coverage for generated text documents, mocked audio transcription, language forwarding, the result contract, and capability discovery; conversion remains independent from frontend files and analysis persistence.

### Phase 6: Browser Voice Compatibility and Audio Reliability

Extended the existing `AudioConverter`, `validation.py`, and `ConversionService` rather than creating a second transcription engine:

- **Browser container & actual-format validation** (`backend/app/converters/validation.py`): Supports `audio/webm`, `audio/webm;codecs=opus`, `audio/ogg`, `audio/mp4`, `audio/wav`, and browser variants (including `MediaRecorder` blobs without filenames or with generic/mislabeled MIME types). Sniffs actual container magic bytes so misdeclared MIME types resolve to the true decodable container while non-audio payloads are rejected with `InvalidFileError`. Preserves `SourceType.VOICE` vs `SourceType.AUDIO` in `ConversionResult` and `SourceMetadata` while routing both through the same `TranscriptionProvider`.
- **Pre-transcription duration probing** (`backend/app/converters/audio_probe.py`): `probe_audio_duration` inspects audio containers before transcription using PyAV when installed (with early packet-scan abort when `MediaRecorder` WebM omits container duration headers, audio-stream presence verification, and interrupted-stream prefix handling) and lightweight pure-Python container parsers for WAV, OGG, MP4, and WebM as fallback. Rejects over-duration or compressed audio bombs with `AudioDurationLimitError` (`413`) before loading or invoking the transcription model.
- **Configurable limits & bounded concurrency** (`backend/app/config.py`, `backend/app/converters/service.py`, `backend/app/converters/errors.py`): Added `conversion_max_audio_duration_seconds`, `conversion_audio_max_concurrent`, `conversion_audio_timeout_seconds`, and `conversion_audio_queue_timeout_seconds`. `ConversionService` enforces bounded audio/voice concurrency via `_AudioConcurrencyGate` and raises `TranscriptionOverloadError` (`503`) when saturated.
- **Honest timeout & privacy** (`backend/app/converters/service.py`, `backend/app/converters/faster_whisper_provider.py`): On timeout, `ConversionService` raises `ConversionTimeoutError` (`504`) without releasing the concurrency slot until the worker thread's `finally:` block finishes, preventing abandoned native inference from oversubscribing capacity. Audio remains in-memory (`BytesIO`), closed after use, with no default persistence or external transmission.
- **Tests**: `backend/tests/test_converters_voice_reliability.py` covers browser MIME/container formats, actual-format sniffing, `VOICE` vs `AUDIO` metadata, pre-transcription duration limits, PyAV missing-duration early abort and cleanup, upload size limits, short recordings, silence, noise warnings, bounded concurrency, async non-blocking execution, and honest timeout capacity retention.

- **Complete isolation from analysis**: `app.converters` has zero imports from `app.analysis`, `app.engines`, `app.db`, or `app.routes`.
- **Offset-preserving normalization**: `normalize_markdown_with_map` builds an O(N) character index map so `SourceSegment.start_offset` and `end_offset` always remain valid slices into the final normalized `ConversionResult.markdown`.
- **Non-blocking timeout enforcement**: `ConversionService` runs synchronous converters in a single-worker `ThreadPoolExecutor` and shuts down with `wait=False` on timeout so timed-out requests do not block the caller.
- **Metadata-only logging**: `ConversionService` logs only converter name, source type, byte size, character count, duration, and warning count.

## Public Interfaces

- `app.converters.ConversionService.convert_bytes(content, *, filename=None, declared_mime_type=None, source_type_hint=None, timeout_seconds=None, max_bytes_override=None) -> ConversionResult` and async `convert_bytes_async(...)`
- `app.converters.ConverterRegistry` (`register`, `unregister`, `get`, `list_converters`, `resolve`)
- `app.converters.BaseConverter` (`supports`, `convert`)
- `app.converters.validate_input`, `sanitize_filename`, `extract_extension`
- `app.converters.normalize_conversion_result`, `normalize_markdown_with_map`, `normalize_segments`
- `app.converters.register_default_converters(registry)`, `app.converters.create_default_registry()`
- `app.converters.TextConverter`, `app.converters.MarkdownConverter`, `app.converters.CsvConverter`, `app.converters.PdfConverter`, `app.converters.DocxConverter`, `app.converters.LegacyDocConverter`, `app.converters.AudioConverter`
- `app.converters.TranscriptionProvider`, `FasterWhisperProvider`, `FakeTranscriptionProvider`, `Transcription`, `TranscriptSegment`
- `app.converters.decode_text_bytes`, `app.converters.DecodedText`
- `app.converters.probe_audio_duration`, `app.converters.AudioProbeResult`
- `app.converters` contracts & errors (`ConversionResult`, `SourceSegment`, `SourceMetadata`, `ConversionWarning`, `SourceType`, `ValidatedInput`, `AudioDurationLimitError`, `TranscriptionOverloadError`, `ConversionError` subclasses)

## Dependencies

- `charset-normalizer>=3,<4` added to `backend/requirements.txt` for controlled fallback encoding detection.
- `pymupdf>=1.23,<2` added to `backend/requirements.txt` for deterministic PDF extraction. Review its dual AGPL/commercial licensing before release.
- `python-docx>=1.1,<2` added to `backend/requirements.txt` for structured DOCX parsing.
- OCR is intentionally absent from normal requirements; install `pytesseract`, Pillow, and Tesseract only when OCR is enabled.
- Legacy `.doc` conversion requires an externally installed LibreOffice/`soffice`; it is optional and not part of application startup.
- Audio transcription requires the separate `backend/requirements-audio.txt`; document conversion does not install or import faster-whisper.

## Phase 8: Conversion Subsystem Hardening and Deployment Readiness

Added fixture-driven fidelity tests covering mandatory and optional requirements, explicit negations, currencies, dates, numeric limits, tables, nested lists, multilingual text, conflicting statements, and timestamped audio transcripts. The tests verify that conversion preserves these details as source content without interpreting, prioritizing, or rewriting the client’s requirements. They also assert that every returned segment is a valid slice of the final Markdown, so offsets remain usable after line-ending and whitespace normalization.

Added `backend/scripts/benchmark_conversion.py` to measure conversion latency by format, PDF latency by page count, audio latency by duration, Whisper cold-start and warm-start behavior, real-time factor, and memory observations where the host exposes them. The script records the Python version, operating system, processor information, and each measured run so results can be compared with a deployment environment. Optional or unavailable measurements are explicitly marked `unexecuted`; the script never substitutes estimates for missing Whisper, OCR, or system dependencies.

Expanded the API and architecture/deployment documentation with curl examples for every conversion endpoint, the response and error contracts, core and optional dependency requirements, and the absence of repository-managed Render configuration. The deployment guidance now explains request limits, timeout separation, bounded audio concurrency, model-cache behavior, worker memory multiplication, temporary-file cleanup, and how a future remote transcription provider can preserve the existing API contract. Updated `backend/.env.example` with the conversion limits, OCR switch, LibreOffice binary setting, audio queue controls, and Whisper configuration examples.

The conversion suite passed 63 tests, including the new Phase 8 regression, fidelity, isolation, and failure-path tests. The benchmark was executed on 2026-12-17 on the recorded local Windows/Python environment; measured text, CSV, and 1-, 5-, and 10-page PDF results are preserved in `docs/INPUT_CONVERSION_BENCHMARK.md`. Audio timing, real-time factor, Whisper cold/warm starts, and process-memory samples were explicitly left unexecuted because `faster-whisper` is not installed, and those local document measurements must not be treated as Render capacity guarantees.

The subsequent six hardening phases preserve the same independent conversion boundary. Their final verification is recorded in `docs/INPUT_CONVERSION_HARDENING_PROGRESS.md`. In the current checkout, compile checks pass; pytest and runtime smoke tests are blocked until the project environment installs its declared dependencies (`pytest`, `pydantic-settings`, FastAPI/Pydantic runtime packages, and optional format packages as needed). No new pass/fail count is claimed for this environment.

The complete backend regression command was also run to check analysis, project, chat, authentication, and conversion behavior together. It is not green in the starting checkout: mock-mode analysis tests have existing expectation mismatches (`mock` versus expected `degraded` and weighted verification values), while non-mock startup tests require the absent `en_core_web_sm` model. These failures were recorded as baseline limitations rather than hidden through test changes, and no analysis engine files were changed during Phase 8.

### Phase 8 limitations

- No Render configuration exists in this repository to validate directly; deployment must set the ASGI command and reverse-proxy body limit.
- Local Whisper performance, peak resident memory, and cold/warm model latency remain unexecuted unless audio dependencies, model cache, and suitable hardware are installed.
- OCR and legacy `.doc` conversion remain optional and require external system packages.
- PDF extraction uses PyMuPDF and requires a licensing decision for proprietary distribution.
- A remote transcription provider is designed by contract but not implemented in Phase 8.

## Final hardening handover

- Conversion remains stateless and does not invoke Gemini.
- Future frontend work should upload/record, review returned Markdown and
  warnings, then submit edited text through the existing analysis contract.
- Real faster-whisper, OCR, and LibreOffice execution remain optional and
  environment-dependent; none is claimed as verified here.

## Exact Test Commands

From `backend/`:

```powershell
# Phase 1–6 converter tests
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_converters_foundation.py tests/test_converters_text_csv.py tests/test_converters_pdf.py tests/test_converters_docx.py tests/test_converters_audio.py tests/test_converters_voice_reliability.py

# Full backend suite in mock mode
$env:ANALYSIS_PROVIDER="mock"; .venv\Scripts\python.exe -m pytest -q
```
