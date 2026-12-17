# Input Conversion Hardening Progress

This document records the six hardening phases and their verification status.

## Phase 1 — Markdown fidelity and source evidence

- Normalization now converts CRLF and standalone CR to LF without stripping
  indentation from Markdown content or code blocks.
- Runs of framing/excess blank lines are handled outside fenced code while
  fenced and indented code content remains intact.
- Source segments are validated against their final Markdown slices. Invalid
  offsets are rejected instead of being clamped.
- Offsets are Python Unicode code-point offsets, inclusive at the start and
  exclusive at the end. JavaScript clients must account for UTF-16 indexing.
- Verification: `python -m compileall -q backend/app/converters backend/tests`.
- Pytest verification is pending because the current environment does not have
  the `pytest` package installed.

## Phase 2 — Format validation and document safety

- Format-specific registry resolution now prefers exact extensions and MIME
  types deterministically.
- Contradictory source-type hints are rejected, while generic octet-stream
  audio remains sniffable.
- PDF OCR rendering is bounded by configurable pixel and execution-time
  limits, with safe dependency, timeout, and failure warnings.
- Corrupt PDF/DOCX errors no longer expose raw parser exception content.
- Verification: `python -m compileall -q backend/app/converters backend/tests`.
- Pytest verification remains pending because the current environment lacks
  `pytest` and the project runtime dependencies.

## Phase 3 — Audio duration validation and transcription reliability

- Container duration metadata is now an early rejection signal; PyAV packet
  scanning continues to validate actual decoded duration.
- Unexpected decode failures are rejected rather than returned as partial,
  successful media.
- Language overrides are checked against supported Whisper language codes.
- Transcript durations and timestamps are required to be finite, non-negative,
  ordered, and within the configured duration limit.
- Verification: `python -m compileall -q backend/app/converters backend/tests`.
- Real faster-whisper inference remains unverified because optional runtime
  dependencies and model weights are unavailable in this environment.

## Phase 4 — Concurrency, timeouts, and resource management

- ConversionService now owns bounded, reusable audio and document executors;
  requests no longer create an unbounded stream of per-request pools.
- Audio and document capacity are independent and configurable. Queue gates
  release only when work actually finishes, including timeout and cancellation
  edge cases.
- `ConversionService.shutdown()` stops accepting work and cleans up both pools.
- Thread timeouts remain soft cancellation boundaries: native work that has
  already started may continue until it returns.
- Verification: `python -m compileall -q backend/app/converters backend/tests`.

## Phase 5 — API security, capability reporting, and deployment configuration

- Conversion rate limiting now uses the client IP regardless of arbitrary
  cookie contents, with bounded expiring in-memory buckets.
- A narrowly scoped middleware bounds conversion request bodies before
  multipart/JSON parsing and also enforces streamed body size.
- Capabilities distinguish optional dependency availability, feature enablement,
  and unknown Whisper model readiness without loading the model.
- Defaults are 20 MiB documents, 25 MiB audio, OCR/legacy DOC disabled, and
  configurable conversion-specific concurrency/rate limits.
- Verification: `python -m compileall -q backend/app backend/tests`.

## Phase 6 — Final regression testing, verification, and handover

- Added focused regression coverage for code-block preservation, exact source
  segment text/slice equality, and contradictory source-type hints.
- Synchronized API, architecture, benchmark, and progress documentation with
  the final limits, rate limiting, capability reporting, offset semantics, and
  frontend handoff guidance.
- Compile verification passed with `python -m compileall -q backend/app
  backend/tests`; `git diff --check` passed.
- Pytest and runtime conversion smoke tests were not executable in this
  checkout because `pytest` and the declared runtime dependency set are not
  installed. Real faster-whisper inference is explicitly unverified.
