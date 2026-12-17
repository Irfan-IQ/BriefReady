# Input Conversion API

The conversion API is stateless and returns Markdown plus provenance. It does not create projects, chats, analysis runs, or call Gemini. Returned `segments` use half-open character offsets into the returned `markdown`.

## `POST /api/v1/inputs/convert`

Multipart fields are `file` (required), `source_type` (`text`, `document`, `audio`, or `voice`, optional), and `language` (optional transcription hint).

```bash
curl -X POST http://localhost:8000/api/v1/inputs/convert -F 'file=@./client-requirements.md;type=text/markdown'
curl -X POST http://localhost:8000/api/v1/inputs/convert -F 'file=@./brief.docx;type=application/vnd.openxmlformats-officedocument.wordprocessingml.document' -F 'source_type=document'
curl -X POST http://localhost:8000/api/v1/inputs/convert -F 'file=@./recording.webm;type=audio/webm' -F 'source_type=voice' -F 'language=en'
```

Success returns `ConversionResult`: `markdown`, source metadata, `warnings`, and `segments`. Failure returns `{"error":{"code":"...","message":"...","details":{}}}` with a non-2xx status.

## `POST /api/v1/inputs/normalize`

Normalizes pasted text without changing the analysis request contract. `format` is `plain`, `text`, or `markdown`.

```bash
curl -X POST http://localhost:8000/api/v1/inputs/normalize -H 'Content-Type: application/json' -d '{"format":"markdown","text":"# Requirements\n\n- Mandatory: CSV export"}'
```

## `GET /api/v1/inputs/capabilities`

Reports registered formats, limits, and optional dependency discovery. It never loads a Whisper model.

```bash
curl http://localhost:8000/api/v1/inputs/capabilities
```

Application upload limits are defense in depth; configure an equivalent reverse-proxy request-body limit. See `INPUT_CONVERSION_ARCHITECTURE.md` for deployment settings.
