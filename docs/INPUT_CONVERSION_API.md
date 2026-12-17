# Input Conversion API

The conversion API is stateless and returns complete Markdown plus provenance. It does not create projects, chats, analysis runs, or call Gemini. Returned `segments` use Python Unicode code-point offsets, inclusive at `start_offset` and exclusive at `end_offset`, into the returned `markdown`; JavaScript clients must account for UTF-16 indexing.

## `POST /api/v1/inputs/convert`

Multipart fields are `file` (required), `source_type` (`text`, `document`, `audio`, or `voice`, optional), and `language` (optional transcription hint).

```bash
curl -X POST http://localhost:8000/api/v1/inputs/convert -F 'file=@./client-requirements.md;type=text/markdown'
curl -X POST http://localhost:8000/api/v1/inputs/convert -F 'file=@./brief.docx;type=application/vnd.openxmlformats-officedocument.wordprocessingml.document' -F 'source_type=document'
curl -X POST http://localhost:8000/api/v1/inputs/convert -F 'file=@./recording.webm;type=audio/webm' -F 'source_type=voice' -F 'language=en'
```

Success returns `ConversionResult`: `markdown`, source metadata, `warnings`, and `segments`. Failure returns `{"error":{"code":"...","message":"...","details":{}}}` with a non-2xx status.

The default safeguards are 20 MiB per document, 25 MiB per audio file, 1 MiB for direct text, 100 PDF pages, and 600 seconds of decoded audio. OCR and legacy `.doc` conversion are disabled by default. Conversion request bodies are bounded before multipart/JSON parsing and conversion rate limiting is IP-based; arbitrary cookies do not create new rate-limit identities.

## `POST /api/v1/inputs/normalize`

Normalizes pasted text without changing the analysis request contract. `format` is `plain`, `text`, or `markdown`.

```bash
curl -X POST http://localhost:8000/api/v1/inputs/normalize -H 'Content-Type: application/json' -d '{"format":"markdown","text":"# Requirements\n\n- Mandatory: CSV export"}'
```

## `GET /api/v1/inputs/capabilities`

Reports registered formats, limits, optional dependency availability, feature enablement, and Whisper readiness (`unknown` until a conversion initializes the model). It never loads a Whisper model or downloads weights.

```bash
curl http://localhost:8000/api/v1/inputs/capabilities
```

Application upload limits are defense in depth; configure an equivalent reverse-proxy request-body limit. See `INPUT_CONVERSION_ARCHITECTURE.md` for deployment settings.
