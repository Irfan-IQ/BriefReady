# Input Conversion Architecture and Deployment Readiness

`app.converters` validates bytes, resolves a converter, extracts content, normalizes Markdown, and maps provenance offsets. It has no imports from `app.analysis`, `app.engines`, `app.db`, or Gemini. Conversion routes call only `ConversionService`; existing analysis routes and `ClientInput`/`AnalysisResponse` contracts are unchanged.

## Dependencies

- Core: FastAPI, Pydantic, `python-multipart`, and `charset-normalizer`.
- PDF: `pymupdf` in `requirements.txt`; review its AGPLv3/commercial licensing before proprietary distribution.
- DOCX: `python-docx` in `requirements.txt`.
- Audio: `requirements-audio.txt` (`faster-whisper` and runtime dependencies). Not needed for startup or document conversion.
- OCR: optional `pytesseract`, Pillow, Tesseract executable, and language data. Disabled by default.
- Legacy `.doc`: optional LibreOffice/`soffice` on `PATH`, invoked headlessly in an isolated temporary profile.

## Render review and operations

No `render.yaml`, Dockerfile, or Procfile is present in the starting repository. A Render service must explicitly install `backend/requirements.txt`, run from `backend/`, and start the ASGI app with its chosen worker count. Do not install `requirements-audio.txt` unless local transcription is intentional.

Local Whisper requires model-cache disk and `WHISPER_DOWNLOAD_ROOT` (or `HF_HOME`/`HF_HUB_CACHE`). The first request may download and load the model; prewarm it and use `WHISPER_LOCAL_FILES_ONLY=true` for offline operation. Each worker has its own model and memory footprint. CPU inference is expensive, so size `CONVERSION_AUDIO_MAX_CONCURRENT` for measured CPU/RAM, not request volume. The existing Render instance has not been measured or proven sufficient for local Whisper inference.

Use a reverse-proxy body limit at or below the application request limits; configure document and audio timeouts separately; bound both document and audio concurrency and queue wait; keep worker count low enough not to multiply Whisper models; monitor 413/429/503/504 conversion responses; and retain no uploads by default. LibreOffice uses `TemporaryDirectory` cleanup, but `--headless`/`--safe-mode` are not a complete security sandbox. Run enabled legacy-DOC processing in a restricted worker or sandbox before public deployment. Thread timeouts are soft cancellation boundaries: already-running native work can continue until it exits.

Default deployment safeguards are `CONVERSION_MAX_FILE_BYTES=20971520`,
`CONVERSION_MAX_AUDIO_BYTES=26214400`, `CONVERSION_MAX_TEXT_BYTES=1048576`,
`CONVERSION_PDF_MAX_PAGES=100`, `CONVERSION_AUDIO_MAX_CONCURRENT=1`, and
`CONVERSION_DOCUMENT_MAX_CONCURRENT=2`. All are configurable; they are not a
capacity guarantee for a hosting plan. No Render configuration is fabricated or
managed by this repository.

## Remote transcription later

`TranscriptionProvider` is the stable boundary. A future HTTP/RPC adapter can send bounded audio bytes and language and receive `{language, duration_seconds, segments:[{start_seconds,end_seconds,text,...}]}`. `AudioConverter` can then produce the same `ConversionResult`, timestamps, warnings, and public API responses. No analysis contract or endpoint needs to change. Provider-specific auth, timeout, overload, and privacy controls stay inside that adapter.

## Verification

```powershell
$env:ANALYSIS_PROVIDER="mock"
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.venv\Scripts\python.exe scripts\benchmark_conversion.py
```

The benchmark prints hardware and actual measurements. The latest local record is in `INPUT_CONVERSION_BENCHMARK.md`; it is not a Render capacity claim. Missing optional dependencies are `unexecuted`.

Later frontend integration should upload a file or recording, let the user
review/edit returned Markdown and warnings, then submit the resulting text
through the existing analysis request contract. No frontend integration is part
of this subsystem.
