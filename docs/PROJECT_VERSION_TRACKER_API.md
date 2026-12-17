# Project Version Tracker API

All endpoints require the existing authenticated developer session and project ownership. There is no standalone-chat version route.

## Endpoints

- `POST /api/v1/projects/{project_id}/versions` creates an explicit immutable snapshot.
- `GET /api/v1/projects/{project_id}/versions?limit=20&before_version=N` returns descending metadata history. `limit` is 1–100 and the response supplies `next_before_version` when more results exist.
- `GET /api/v1/projects/{project_id}/versions/latest` returns the highest project version, or 404 when history is empty.
- `GET /api/v1/projects/{project_id}/versions/{version_id}` returns one complete snapshot.

## Creation envelope

```json
{
  "title": "Initial project scope",
  "description": "Snapshot after review",
  "snapshot_format": "manual_snapshot",
  "schema_version": 1,
  "snapshot": {"brief_markdown": "# Example project"},
  "source_metadata": {"source_type": "manual"},
  "idempotency_key": "optional-client-key"
}
```

The outer object rejects unknown fields. Titles are trimmed and cannot be blank; formats are bounded identifiers; schema versions are positive. Snapshot JSON must be an object, contain only JSON values and finite numbers, be at most 512 KiB serialized UTF-8, and be at most 20 levels deep. Optional source metadata is opaque and bounded to 32 KiB; it is not proof that the snapshot content is verified.

`content_digest` is SHA-256 over canonical compact UTF-8 JSON containing `snapshot_format`, `schema_version`, and `snapshot`; object keys are sorted and array order is preserved. It identifies content and does not establish truth.

## Numbering, idempotency, and immutability

Numbers start at 1 independently for each project. Creation locks the project row in PostgreSQL. A repeated idempotency key with identical creation metadata returns the original version; the same key with different metadata returns 409. Without a key, identical content may create another version. There are no edit, delete, restore, comparison, or graph endpoints.

## Errors and examples

Errors use the application's `{error: {code, message}}` envelope: 401 authentication required, 404 missing/unauthorized project or version, 409 idempotency/concurrency conflict, 413 oversized request, and 422 invalid envelope.

```bash
curl -X POST http://localhost:8000/api/v1/projects/PROJECT_ID/versions \
  -H 'Content-Type: application/json' \
  -H 'Cookie: briefready_session=SESSION_COOKIE' \
  --data '{"title":"Initial scope","snapshot_format":"manual_snapshot","schema_version":1,"snapshot":{"brief_markdown":"# Scope"}}'

curl -H 'Cookie: briefready_session=SESSION_COOKIE' \
  http://localhost:8000/api/v1/projects/PROJECT_ID/versions/latest
```

Project deletion follows the existing project cascade and removes its versions. Deleting a source chat does not affect an already stored snapshot.
