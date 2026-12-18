# Project Version Tracker API

## Current comparison contract

`POST /api/v1/projects/{project_id}/versions/compare` accepts:

```json
{"base_version_id":"uuid","target_version_id":"uuid","include_graph":true,"graph_change_types":["modified","added"]}
```

Canonical version detail uses `snapshot_format: "project_requirement_ledger"`, `schema_version: 1`, and a `snapshot` object shaped as:

```json
{"project_id":"uuid","project_type":"software","requirements":[{"stable_id":"req-id","statement":"Online ordering is required.","category":"feature","status":"confirmed","lifecycle":"active","modality":"required","polarity":"positive","verification":{"state":"supported","method":"hybrid","issues":[]},"evidence":[{"source_id":"client_request","quote":"Online ordering","start":0,"end":15}],"source_references":["S001"],"conflicts_with":[],"superseded_by":null,"review_reason":"","last_event":{"change":"new","analysis_id":"run-id"}}]}
```

Comparison responses use the same requirement object for `changes[].base` and `changes[].target`. `match_method` is one of `stable_id`, `explicit_supersession`, `exact_content`, `semantic_equivalence`, `semantic_clarification`, or `unresolved`. Primary `change_type` is one of `common`, `added`, `removed`, `modified`, `clarified`, `superseded`, `rejected`, or `uncertain`. `flags` reports changed fields independently. `graph.nodes` contain `id`, `version_id`, `stable_requirement_id`, `label`, `status`, `lifecycle`, and `change_type`; `graph.edges` contain `id`, `source`, `target`, `relationship`, and `explanation`. Optional `graph_change_types` filters graph nodes and edges while leaving the full comparison and summary unchanged.

The authenticated response contains `project_id`, directional version IDs, `snapshot_format`, `schema_version`, `comparison_status`, `semantic_status`, `changes`, `conflicts`, `summary`, `warnings`, and optional `graph`. `changes` carry an exclusive primary `change_type`, `match_method`, before/after records, field `flags`, evidence, and explanation. Conflicts carry deterministic `id`, `source` (`ledger`, `semantic`, or `revision`), `classification`, associated stable IDs, evidence, explanation, and `review_recommended`. `summary` counts exclusive change types and unresolved conflicts separately. Graph nodes reference a version and stable requirement ID; all edges reference existing nodes.

Both versions must belong to the authorized project and be trusted canonical ledger snapshots. Manual snapshots remain retrievable through the existing GET routes but comparison returns 422. Cross-project version IDs return 404. The existing Gmail project guard still applies. Comparison is read-only and never invokes Gemini. Results are cached only when complete, in a bounded 16-entry process-local cache keyed by project, directional digests, algorithm version, model identity, thresholds, and graph option. Authorization precedes cache lookup.

`POST /api/v1/projects/{project_id}/versions/canonical-checkpoint` deliberately captures a populated existing ledger as a server-generated baseline. It returns 201 with a new version, 200 with the latest unchanged canonical version, or 409 if the ledger has no meaningful scope. It requires the same authenticated owner and Gmail guard as other project version routes.

The server reserves `snapshot_format=project_requirement_ledger` and `idempotency_key` values beginning with `server:` for trusted capture. Existing manual creation remains available for other formats. Canonical snapshots are limited to 2 MiB and 500 requirements per comparison; semantic candidate matching is limited to 256 pairs and semantic conflict scanning to 128 pairs. Limits return a controlled error or `comparison_status=limited`, with warnings. Exact matching remains available if local models are missing or time out.

## Original storage API foundation (historical)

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
