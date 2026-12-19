# Project Version Tracker Architecture

## Current Option B integration

The original storage design below describes the foundation before this integration. Current implementation details are in [VERSION_TRACKER_INTEGRATION_ARCHITECTURE.md](VERSION_TRACKER_INTEGRATION_ARCHITECTURE.md). `ProjectVersion` now stores both manual opaque snapshots and server-captured `project_requirement_ledger` schema 1 snapshots. The latter are constructed from `Project.requirement_ledger`; capture is transaction owned by the caller. The comparison engine reads only trusted immutable canonical versions and never changes the live ledger. `BriefVersion` remains independent.

Capture runs after verified project analysis, owner requirement review, and successful clarification application finalization. A populated legacy ledger can be recorded as a baseline at the actual capture time. Semantic matching uses existing local ONNX models when available, with stable ID and exact matching first. Explicit ledger relationships and evidence-gated NLI candidates produce conflict records. Graph data derives from comparison results. No new database table or migration was added.

## Original storage foundation (historical)

## Boundary

Project versions are immutable, project-owned snapshots of an explicitly supplied generic JSON object. They are storage and retrieval infrastructure only; they are not a canonical requirements ledger and do not infer state from chats or analysis runs.

`BriefVersion` remains the revision history of one analysis run's Markdown brief. Its numbering and API are unchanged. `ProjectVersion` is independently numbered per project and can contain any validated snapshot format/schema version.

## Existing infrastructure

Projects are owned by `Project.user_id`; platform routes use `require_project()` and return a not-found response for missing or unauthorized projects. Standalone chats have no project and cannot own project versions. SQLAlchemy models use string UUIDs, UTC-aware timestamps, and JSON/JSONB through the shared `JsonData` type. Alembic currently ends at `0011_clarification_submission_limits`.

## Proposed model

`project_versions` stores `id`, `project_id`, `created_by_user_id`, project-scoped `version_number`, immutable title/description, `snapshot_format`, positive `schema_version`, opaque `snapshot_json`, a deterministic SHA-256 `content_digest`, optional bounded `source_metadata`, optional project-scoped `idempotency_key`, and `created_at`.

The project and creator are foreign keys. Project deletion follows the application's existing project cascade and removes its snapshots; deleting a source chat does not affect a stored snapshot because no source object is required by the model.

## Lifecycle and concurrency

The creation service validates and deep-copies the envelope, locks the project row with `SELECT FOR UPDATE`, checks idempotency, calculates `max(version_number) + 1`, inserts, commits, and refreshes. The `(project_id, version_number)` and `(project_id, idempotency_key)` constraints are final safeguards. A supplied idempotency key replays only the same canonical creation content; a different payload conflicts.

## Contract and digest

The envelope is intentionally pipeline-independent. Snapshot JSON is an object with bounded serialized size and nesting depth; its contents are not interpreted. `schema_version` describes the payload format and is distinct from `version_number`. The digest canonicalizes format, schema version, and snapshot with sorted keys, compact UTF-8 JSON, preserved array order, and rejected non-finite numbers. It provides integrity/content identification, not truth or semantic verification.

## Access and future boundary

All endpoints require the existing authenticated user dependency and project ownership. History returns metadata only; detail/latest return the stored opaque payload. No comparison, contradiction detection, graph, automatic capture, restore, edit, or frontend behavior is part of this infrastructure. A future Option B adapter will construct a full project snapshot and call the generic service.

## Expected files

The implementation adds a model and migration, generic contracts/validation and service modules, an authenticated project-version router, focused tests, and API/future integration documentation. Existing analysis modules, analysis schemas/routes, `BriefVersion`, clarification forms, conversion, Gmail, and frontend files are intentionally out of scope.
